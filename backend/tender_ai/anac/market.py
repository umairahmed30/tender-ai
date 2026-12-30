"""Read who won past contracts, and the early notices that come before a call for tenders.

Results come from ANAC's register and from TED, early notices from ANAC. Every record keeps its number
and the address of its public page. Reading starts with the newest days and goes further back in
later updates, so one update never takes long. Direct awards below the limit (about 7,000 a day) are
left out.
"""

import json
import logging
import re
import time
from datetime import date, datetime, timedelta

import requests

from tender_ai.anac import notices as anac
from tender_ai.anac.codes import cpv_code, place_code
from tender_ai.collector import site_rules
from tender_ai.collector.crawler import public_get
from tender_ai.core.config import ANAC_SITE, HEADERS
from tender_ai.database.connection import database
from tender_ai.database.notices import ROME, values
from tender_ai.ted.client import post_search

logger = logging.getLogger(__name__)

# The groups of the website: 7 are results, 1 plans, 5a and 5b market surveys.
RESULTS, EARLY = "7", "1,5a,5b"
KINDS = {
    "INDAGINI_DI_MERCATO": "survey",
    "AVVISI_DI_PRE-INFORMAZIONE": "plan",
}
HISTORY_DAYS = 365
# Days read at a time, and seconds that each source may take in one update.
SOURCES = {"early": (7, 30), "ted": (7, 40), "results": (2, 60)}
TED_FIELDS = [
    "publication-number",
    "publication-date",
    "procedure-identifier",
    "notice-title",
    "buyer-name",
    "classification-cpv",
    "place-of-performance",
    "result-lot-identifier",
    "winner-name",
    "winner-identifier",
    "result-value-notice",
    "result-value-cur-notice",
    "estimated-value-lot",
    "tender-value",
    "received-submissions-type-code",
    "received-submissions-type-val",
    "contract-conclusion-date",
    "contract-duration-end-date-lot",
    "duration-period-value-lot",
    "duration-period-unit-lot",
    "framework-agreement-lot",
]


def create_market(db):
    """Create the tables. ``awards`` has one row for each lot that was won, ``market_read`` the days read so far."""
    db.execute("""CREATE TABLE IF NOT EXISTS awards (
        procedure TEXT NOT NULL, lot TEXT NOT NULL, source TEXT NOT NULL, notice TEXT NOT NULL,
        ted_notice TEXT NOT NULL DEFAULT '', published TEXT NOT NULL, title TEXT NOT NULL, cig TEXT NOT NULL DEFAULT '',
        buyer TEXT NOT NULL, buyer_key TEXT NOT NULL,
        cpv TEXT NOT NULL DEFAULT '', place TEXT NOT NULL DEFAULT '', estimated REAL, price REAL,
        framework INTEGER NOT NULL DEFAULT 0, offers INTEGER, winners TEXT NOT NULL,
        ends TEXT, ends_from TEXT NOT NULL DEFAULT '', url TEXT NOT NULL,
        PRIMARY KEY (procedure, lot))""")
    for name in ("buyer_key", "published", "ends", "ted_notice"):
        db.execute(f"CREATE INDEX IF NOT EXISTS awards_{name} ON awards ({name})")
    db.execute("""CREATE TABLE IF NOT EXISTS early_notices (
        notice TEXT PRIMARY KEY, procedure TEXT NOT NULL, kind TEXT NOT NULL, published TEXT NOT NULL, deadline TEXT,
        title TEXT NOT NULL, buyer TEXT NOT NULL, buyer_key TEXT NOT NULL, cpv TEXT NOT NULL DEFAULT '',
        place TEXT NOT NULL DEFAULT '', value REAL, documents TEXT NOT NULL DEFAULT '', url TEXT NOT NULL)""")
    # TED often gives only the name of a winner. Other notices of the same company have its tax code.
    db.execute("CREATE TABLE IF NOT EXISTS winner_codes (name TEXT PRIMARY KEY, code TEXT NOT NULL)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS market_read (source TEXT PRIMARY KEY, newest TEXT NOT NULL, oldest TEXT NOT NULL)"
    )


def buyer_key(name):
    """Reduce a buyer's name to letters and digits, because each notice writes it a little differently."""
    return re.sub(r"[\W_]+", "", name or "").upper()


def member(name, code):
    """Describe one winner. The name and tax code of a private person are not kept."""
    code = re.sub(r"\W", "", str(code or "")).upper()
    if re.fullmatch(r"[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]", code):
        return {"name": "", "code": "", "person": True}
    return {"name": anac.text(name), "code": code, "person": False}


def _sections(entry):
    """Take an ANAC notice apart into its description, first buyer, lots and link to the documents."""
    templates = entry.get("templates") or [{}]
    template = next((t for t in templates if t.get("lingua") == "it"), templates[0]).get("template") or {}
    sections = {str(s.get("name"))[:6]: s for s in template.get("sections") or []}
    buyers = (sections.get("SEZ. A", {}).get("fields") or {}).get("soggetti_sa") or [{}]
    about = template.get("metadata") or {}
    lots = sections.get("SEZ. C", {}).get("items") or []
    documents = (sections.get("SEZ. B", {}).get("fields") or {}).get("documenti_di_gara_link")
    return about, buyers[0], lots, anac.link(documents)


def _amount(value):
    try:
        return float(value) if value and float(value) > 0 else None
    except (TypeError, ValueError):
        return None


def results(entry):
    """Turn one ANAC result into a row for each lot that has a winner."""
    about, buyer, lots, _ = _sections(entry)
    ted = anac.TED_LINK.search(about.get("link_eform_ted") or "")
    rows = []
    for number, lot in enumerate(lots, 1):
        winners = []
        for offer in lot.get("aggiudicatari") or lot.get("aggiudicatari_ad") or []:
            members = [
                member(s.get("denominazione"), s.get("codice_fiscale")) for s in offer.get("soggetti") or []
            ]
            if members:
                winners.append({"amount": _amount(offer.get("importo")), "members": members})
        if not winners:
            continue  # The lot was not awarded, or the award was taken back.
        name = anac.text(buyer.get("denominazione_amministrazione"))
        cig = anac.text(lot.get("cig")).upper()
        rows.append(
            dict(
                procedure=entry["idAppalto"],
                lot=cig or str(number),
                source="anac",
                notice=entry["idAvviso"],
                ted_notice=ted[1] if ted else "",
                published=anac.published_at(entry)[:10],
                title=anac.text(lot.get("descrizione")) or anac.text(about.get("descrizione")),
                cig=cig,
                buyer=name,
                buyer_key=buyer_key(name),
                cpv=cpv_code(anac.text(lot.get("cpv"))),
                place=place_code(lot.get("luogo_nuts")) or place_code(lot.get("luogo_istat")),
                estimated=_amount(lot.get("valore_complessivo_stimato")),
                price=_amount(lot.get("valore_offerta_vincente")) or _amount(lot.get("valore_affidamento")),
                framework=int("quadro," in str(lot.get("accordo_quadro") or "").lower()),
                offers=None,
                winners=winners,
                ends=None,
                ends_from="",
                url=f"{ANAC_SITE}/esiti/{entry['idAvviso']}",
            )
        )
    return rows


def _add_time(day, amount, unit):
    """Add a contract's duration to a day. Returns None for units that cannot be counted."""
    start, amount = date.fromisoformat(day), float(amount)
    months = {"MONTH": 1, "YEAR": 12}.get(unit)
    if months and amount == int(amount):
        total = start.month - 1 + int(amount) * months
        year, month = start.year + total // 12, total % 12 + 1
        for last in range(start.day, 27, -1):
            try:
                return date(year, month, last).isoformat()
            except ValueError:
                continue
        return date(year, month, start.day).isoformat()
    days = {"DAY": 1, "WEEK": 7}.get(unit)
    return (start + timedelta(days=amount * days)).isoformat() if days else None


def contract_end(notice):
    """Return the last day and where it comes from: "stated" or "calculated". Lots that differ give nothing."""
    stated = {day[:10] for day in values(notice.get("contract-duration-end-date-lot"))}
    if stated:
        return (stated.pop(), "stated") if len(stated) == 1 else (None, "")
    signed = {day[:10] for day in values(notice.get("contract-conclusion-date"))}
    amounts, units = (set(values(notice.get(f"duration-period-{name}-lot"))) for name in ("value", "unit"))
    if len(signed) == len(amounts) == len(units) == 1:
        try:
            if end := _add_time(signed.pop(), amounts.pop(), units.pop()):
                return end, "calculated"
        except (ValueError, OverflowError):
            pass
    return None, ""


def ted_result(notice):
    """Turn a TED award notice into one row. With several lots, TED does not say safely who won which one."""
    # A winner of two lots is listed twice, but its tax code once, and the orders can differ. So a code is
    # only used when there is one winner.
    names, codes = values(notice.get("winner-name")), values(notice.get("winner-identifier"))
    unique = list(dict.fromkeys(names))
    if not unique or values(notice.get("result-value-cur-notice")) not in ([], ["EUR"]):
        return None
    single = len(values(notice.get("result-lot-identifier"))) == 1
    price = _amount("".join(values(notice.get("result-value-notice"))[:1]))
    offered = values(notice.get("tender-value"))
    if len(unique) == len(codes) == 1:
        members = [member(unique[0], codes[0])]
    elif any(member("", code)["person"] for code in codes):
        # One of them is a private person, and TED does not say which.
        members = [{"name": "", "code": "", "person": True} for _ in unique]
    else:
        members = [member(name, "") for name in unique]
    # Several winners with one offer are a group. With an offer each, they share a framework agreement.
    if single and (len(offered) == 1 or len(members) == 1):
        won = _amount(offered[0]) if len(offered) == 1 else None
        winners = [{"amount": won, "members": members}]
    else:
        winners = [{"amount": None, "members": [one]} for one in members]
    estimates = values(notice.get("estimated-value-lot"))
    counts = (
        dict.fromkeys(values(notice.get("received-submissions-type-code"))),
        values(notice.get("received-submissions-type-val")),
    )
    ends, ends_from = contract_end(notice)
    number, name = notice["publication-number"], " ".join(values(notice.get("buyer-name"))[:1])
    return dict(
        procedure=notice.get("procedure-identifier") or number,
        lot=f"ted {number}",
        source="ted",
        notice=number,
        ted_notice=number,
        published=str(notice.get("publication-date") or "")[:10],
        title=" ".join(values(notice.get("notice-title"))[:1]).split(" – ", 2)[-1],
        cig="",
        buyer=name,
        buyer_key=buyer_key(name),
        cpv="".join(values(notice.get("classification-cpv"))[:1]),
        place="".join(values(notice.get("place-of-performance"))[:1]),
        estimated=_amount(estimates[0]) if single and len(estimates) == 1 else None,
        # The offer that won. The value of the notice can include options.
        price=winners[0]["amount"] or price if single else price,
        framework=int(
            any(kind not in ("none", "") for kind in values(notice.get("framework-agreement-lot")))
        ),
        offers=int(counts[1][0]) if single and "tenders" in counts[0] and len(counts[1]) == 1 else None,
        winners=winners,
        ends=ends,
        ends_from=ends_from,
        url=f"https://ted.europa.eu/it/notice/-/detail/{number}",
    )


def early(entry):
    """Turn a plan or a market survey into one row."""
    kind = next(
        (kind for start, kind in KINDS.items() if str(entry.get("tipologia")).startswith(start)), None
    )
    about, buyer, lots, documents = _sections(entry)
    title = anac.text(about.get("titolo")) or anac.text(about.get("descrizione"))
    if not kind or not (title or lots):
        return None
    name = anac.text(buyer.get("denominazione_amministrazione"))
    first = lots[0] if lots else {}
    amounts = [_amount(lot.get("valore_complessivo_stimato")) for lot in lots]
    closing = entry.get("dataScadenza") or first.get("termine_invito")
    return dict(
        notice=entry["idAvviso"],
        procedure=entry["idAppalto"],
        kind=kind,
        published=anac.published_at(entry)[:10],
        deadline=closing and datetime.fromisoformat(closing).astimezone(ROME).strftime("%Y-%m-%d %H:%M"),
        title=title or anac.text(first.get("descrizione")),
        buyer=name,
        buyer_key=buyer_key(name),
        cpv=cpv_code(anac.text(first.get("cpv"))),
        place=place_code(first.get("luogo_nuts")) or place_code(first.get("luogo_istat")),
        value=sum(amounts) if amounts and all(amounts) else None,
        documents=documents or anac.link(first.get("documenti_di_gara_link")),
        url=f"{ANAC_SITE}/avvisi/{entry['idAvviso']}",
    )


def _insert(db, table, row):
    """Save one row, given as {column: value}. Lists are saved as JSON."""
    names = ", ".join(row)
    db.execute(
        f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({', '.join('?' * len(row))})",
        [
            json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
            for value in row.values()
        ],
    )


def save_result(db, row):
    """Save one result. A newer notice replaces an older one, and TED only fills what ANAC does not have."""
    old = db.execute(
        "SELECT published FROM awards WHERE procedure=? AND lot=?", (row["procedure"], row["lot"])
    ).fetchone()
    if old and old[0] > row["published"]:
        return
    number = row["ted_notice"]
    if number and row["source"] == "ted":
        # Reading it again later must not bring a second row for the same award.
        updated = db.execute(
            "UPDATE awards SET ends=?, ends_from=? WHERE ted_notice=? AND source='anac'",
            (row["ends"], row["ends_from"], number),
        )
        if updated.rowcount:
            return
    elif number:
        known = "SELECT ends, ends_from FROM awards WHERE ted_notice=? AND ends IS NOT NULL LIMIT 1"
        if found := db.execute(known, (number,)).fetchone():
            row = {**row, "ends": found[0], "ends_from": found[1]}
        db.execute("DELETE FROM awards WHERE ted_notice=? AND source='ted'", (number,))
    _insert(db, "awards", row)
    known = {(m["name"], m["code"]) for offer in row["winners"] for m in offer["members"] if m["code"]}
    db.executemany("INSERT OR REPLACE INTO winner_codes VALUES (?, ?)", known)


def _anac_rows(session, since, until, groups):
    """Yield the notices of some groups, page after page. Notices that ANAC blacked out are skipped."""
    page, pages = 0, 1
    while page < pages:
        reply = anac._page(session, since, until, page, groups)
        pages = reply["totalPages"]
        yield from (entry for entry in reply["content"] if not entry.get("oscurato"))
        page += 1
        time.sleep(anac.PAUSE)


def _ted_rows(since, until):
    """Yield the Italian award notices of TED for some days, newest first."""
    query = (
        "form-type=result AND buyer-country=ITA AND "
        f"publication-date>={since:%Y%m%d} AND publication-date<={until:%Y%m%d} SORT BY publication-number DESC"
    )
    page = 1
    while True:
        body = {"query": query, "fields": TED_FIELDS, "limit": 100, "page": page, "scope": "ALL"}
        found = post_search(body).json().get("notices", [])
        yield from found
        time.sleep(1.5)
        if len(found) < 100:
            return
        page += 1


def _read(source, session, since, until):
    """Read and save one part. It is saved as a whole, so a part that broke off is read again."""
    if source == "ted":
        rows = [row for notice in _ted_rows(since, until) if (row := ted_result(notice))]
    elif source == "results":
        rows = [row for entry in _anac_rows(session, since, until, RESULTS) for row in results(entry)]
    else:
        rows = [row for entry in _anac_rows(session, since, until, EARLY) if (row := early(entry))]
    with database(initialize=True) as db:
        create_market(db)
        for row in rows:
            if source == "early":
                _insert(db, "early_notices", row)
            else:
                save_result(db, row)
        old = db.execute("SELECT newest, oldest FROM market_read WHERE source=?", (source,)).fetchone()
        days = [since.isoformat(), until.isoformat(), *(old or ())]
        db.execute("INSERT OR REPLACE INTO market_read VALUES (?, ?, ?)", (source, max(days), min(days)))
    return len(rows)


def parts(state, days, today):
    """List the parts still to read: first what is new, then further and further back."""
    first = today - timedelta(days=HISTORY_DAYS)
    if state:
        newest, oldest = (date.fromisoformat(day) for day in state)
        # Read the last day again, because it was not over.
        since = max(newest, first)
        while since < today or since == newest == today:
            until = min(since + timedelta(days=days), today)
            yield since, until
            if until == today:
                break
            since = until
    else:
        oldest = today
    while oldest > first:
        since = max(oldest - timedelta(days=days), first)
        yield since, oldest
        oldest = since


def update(progress=None):
    """Read the newest results and early notices, then older ones while there is time.

    Returns the number of records by source. A source that does not answer waits for the next update.
    """
    today, found, failed = date.today(), {}, []
    with requests.Session() as session:
        refused = site_rules.refusal(session, anac.SEARCH, HEADERS, public_get)
        for number, (source, (days, seconds)) in enumerate(SOURCES.items()):
            if progress:
                progress(number, len(SOURCES))
            if refused and source != "ted":
                failed.append(refused)
                continue
            with database(initialize=True) as db:
                create_market(db)
                state = db.execute(
                    "SELECT newest, oldest FROM market_read WHERE source=?", (source,)
                ).fetchone()
            stop, found[source] = time.monotonic() + seconds, 0
            try:
                for since, until in parts(state, days, today):
                    found[source] += _read(source, session, since, until)
                    if time.monotonic() >= stop:
                        break
            except (requests.RequestException, ValueError) as exc:
                logger.warning("Market data (%s) stopped: %s", source, exc)
                failed.append(source)
    if len(failed) == len(SOURCES):
        raise RuntimeError("No source of market data answered.")
    return found
