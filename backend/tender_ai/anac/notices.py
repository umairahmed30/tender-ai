"""Get open tenders from ANAC's register, the Piattaforma per la Pubblicità a Valore Legale.

TED only has tenders above the EU limits. Since 2024 every Italian tender is also
published here, so this module adds the ones that TED does not have. Each notice is
turned into the same fields as a TED notice, and everything after that works alike.

The search is the one behind the public website. It needs no login, but it is not a
documented service and may change.
"""

import argparse
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from html import unescape
from textwrap import shorten

import requests

from tender_ai.anac.codes import cpv_code, place_code
from tender_ai.collector import site_rules
from tender_ai.collector.crawler import public_get
from tender_ai.collector.title_match import same_buyer
from tender_ai.core.config import ANAC_RAW_DIR, ANAC_SITE, HEADERS
from tender_ai.database.connection import database
from tender_ai.database.notice_summary import save_summary
from tender_ai.database.notices import (
    ROME,
    create_table,
    deadlines,
    describe_history,
    is_open,
    save_codes,
    saved_history,
    title_key,
    values,
)
from tender_ai.ted.fetch_notices import save_notice

logger = logging.getLogger(__name__)

SEARCH = f"{ANAC_SITE}/api/v0/avvisi"
# The groups of notices that the website lists as "Bandi e avvisi di indizione".
CALLS = "2,4"
PAGE_SIZE = 100
PAUSE = 1
# The first run looks back this far. Later runs start a little before the newest saved notice.
FIRST_DAYS = 90
OVERLAP = 7
# The search is read in parts of this many days. Each part is saved at once, so a problem never costs more than one.
PART_DAYS = 7
# Seconds to wait before the second, third and fourth try of a page.
WAITS = (10, 30, 90)
TITLE_LENGTH = 300
TED_LINK = re.compile(r"NOTICE:(\d+-\d{4})")


class Refused(RuntimeError):
    """The website asks tools not to use the search."""


def text(value):
    """Clean one text. ANAC has some letters as HTML codes and backslashes before some quotes."""
    return " ".join(unescape(str(value or "")).replace('\\"', '"').split())


def link(value):
    """Repair the small mistakes in links typed by buyers. Returns "" for text that is no link."""
    found = re.sub(r"[\r\n\t]+", "", unescape(str(value or ""))).strip().replace("\\", "/")
    if re.match(r"[\w-]+(\.[\w-]+)+(/|$)", found):
        found = "https://" + found
    return found.replace(" ", "%20") if re.match(r"https?://[\w-]+(\.[\w-]+)+", found, re.I) else ""


def unique(items):
    return list(dict.fromkeys(item for item in items if item))


def convert(entry):
    """Turn an ANAC notice into the fields of a TED notice."""
    templates = entry.get("templates") or [{}]
    template = next((t for t in templates if t.get("lingua") == "it"), templates[0]).get("template") or {}
    about = template.get("metadata") or {}
    # The three sections are A (buyer), B (procedure) and C (lots).
    sections = {str(s.get("name"))[:6]: s for s in template.get("sections") or []}
    buyers = (sections.get("SEZ. A", {}).get("fields") or {}).get("soggetti_sa") or []
    procedure = sections.get("SEZ. B", {}).get("fields") or {}
    lots = sections.get("SEZ. C", {}).get("items") or []

    described = unique(text(lot.get("descrizione")) for lot in lots)
    description = text(about.get("descrizione")) or " ".join(described[:1])
    # National notices have no title, only a description that can be long.
    title = text(about.get("titolo")) or shorten(description, TITLE_LENGTH, placeholder=" …")
    kinds = unique(text(lot.get("cpv")) for lot in lots)
    # TED writes "Italia – kind of work – title". The same form keeps lists and title search alike.
    title = " – ".join(["Italia", kinds[0], title]) if kinds else title
    amounts = [float(lot.get("valore_complessivo_stimato") or 0) for lot in lots]
    links = unique(
        link(item.get("documenti_di_gara_link"))
        for item in (procedure, *lots)
        if item.get("documenti_di_gara_link")
    )
    # The certificate (SOA) category of the works, for example OG 1.
    works = unique(
        f"Categoria di lavori: {text(category.get('descrizione'))}"
        for lot in lots
        for category in lot.get("categorie") or []
        if re.match(r"O[GS]\b", text(category.get("codice")))
    )
    codes = unique(text(lot.get("cig")).upper() for lot in lots)
    codes = [code for code in codes if re.fullmatch(r"[A-Z0-9]{10}", code)]
    notice = {
        "source": "anac",
        "cig": codes,
        "publication-number": codes[0] if codes else f"ANAC-{entry['idAppalto'][:8]}",
        "publication-date": str(entry.get("dataPubblicazione") or "")[:10],
        "notice-type": entry.get("codiceScheda"),
        "procedure-identifier": entry["idAppalto"],
        "notice-identifier": entry["idAvviso"],
        "buyer-name": {"ita": unique(text(b.get("denominazione_amministrazione")) for b in buyers)},
        "notice-title": {"ita": title},
        "description-proc": {"ita": description},
        "description-lot": {"ita": described if len(described) > 1 else []},
        "classification-cpv": unique(map(cpv_code, kinds)),
        "place-of-performance": unique(
            place_code(lot.get("luogo_nuts")) or place_code(lot.get("luogo_istat")) for lot in lots
        ),
        "selection-criterion-description-lot": {"ita": works},
        "document-url-lot": links,
        "BT-15-Lot": links,
        "links": {"html": {"ITA": f"{ANAC_SITE}/bandi/{entry['idAvviso']}"}},
    }
    if len(lots) > 1:
        notice["lots"] = [
            dict(
                title=text(lot.get("descrizione")),
                cig=text(lot.get("cig")).upper(),
                value=f"{amount:.2f}" if amount else None,
                deadline=None,
            )
            for lot, amount in zip(lots, amounts, strict=True)
        ]
    if sum(amounts):
        notice["estimated-value-proc"] = f"{sum(amounts):.2f}"
        notice["estimated-value-cur-proc"] = "EUR"
    if entry.get("dataScadenza"):
        # The time is given in UTC, for example 11:00 for noon in Italy in winter.
        closing = datetime.fromisoformat(entry["dataScadenza"]).astimezone(ROME).isoformat()
        notice["deadline-receipt-tender-date-lot"] = [closing[:10]]
        notice["deadline-receipt-tender-time-lot"] = [closing[11:16]]
    if match := TED_LINK.search(about.get("link_eform_ted") or ""):
        notice["ted-notice"] = match[1]
    # The contract duration is left out: ANAC gives a number without saying days, months or years.
    return notice


def fetch(session, since, until):
    """Read every call for tenders published between two days, the oldest first."""
    found = {}
    page, pages = 0, 1
    while page < pages:
        reply = _page(session, since, until, page)
        pages = reply["totalPages"]
        for entry in reply["content"]:
            if not entry.get("oscurato"):
                found[entry["idAvviso"]] = entry
        page += 1
        time.sleep(PAUSE)
    return sorted(found.values(), key=published_at)


def published_at(entry):
    return str(entry.get("dataPubblicazione"))


def _page(session, since, until, page, groups=CALLS):
    """Ask for one page of the search, trying again when ANAC does not answer."""
    query = {
        "dataPubblicazioneStart": since.strftime("%d/%m/%Y"),
        "dataPubblicazioneEnd": until.strftime("%d/%m/%Y"),
        "codiceScheda": groups,
        "page": page,
        "size": PAGE_SIZE,
    }
    for wait in (*WAITS, None):
        try:
            response = session.get(SEARCH, params=query, headers=HEADERS, timeout=60)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            if wait is None:
                raise
            logger.warning("ANAC did not answer (%s). Trying again in %s seconds.", type(exc).__name__, wait)
            time.sleep(wait)


def history(versions, steps=()):
    """Continue a deadline history with newer versions of the notice."""
    steps = list(steps)
    for notice in versions:
        found, published = deadlines(notice), notice["publication-date"]
        if not found or (
            steps and (steps[-1]["deadline"] == found[-1] or published <= steps[-1]["published"])
        ):
            continue
        steps.append(
            dict(deadline=found[-1], notice=notice["notice-identifier"][:8], published=published, reason="")
        )
    return steps


def first_day(db):
    """Choose where to start reading, so that a missed day or part is made up for."""
    today = date.today()
    db.execute("CREATE TABLE IF NOT EXISTS anac_read (id INTEGER PRIMARY KEY CHECK (id = 1), until TEXT)")
    if row := db.execute("SELECT until FROM anac_read").fetchone():
        newest = row[0]
    else:
        # A database from before this table. Without codes, TED's tenders still need theirs.
        newest = db.execute("SELECT MAX(publication_date) FROM tenders WHERE source = 'anac'").fetchone()[0]
        if not newest or not db.execute("SELECT 1 FROM tender_codes").fetchone():
            return today - timedelta(days=FIRST_DAYS)
    # Notices can be published with an earlier date.
    return min(date.fromisoformat(newest[:10]), today) - timedelta(days=OVERLAP)


def parts(since, until):
    """Split the days into parts. Each starts with the last day of the one before, so no notice falls between."""
    while True:
        end = min(since + timedelta(days=PART_DAYS), until)
        yield since, end
        if end >= until:
            return
        since = end


def saved_calls(db):
    """List title, last day and notice of the saved tenders, to recognise one that came from TED."""
    known = {}
    for (raw,) in db.execute("SELECT notice FROM notice_details"):
        notice = json.loads(raw)
        if notice.get("source") == "anac":
            continue  # Two notices of one buyer are two tenders.
        for day in {closing[:10] for closing in deadlines(notice)[-1:]}:
            known.setdefault((own_title(notice), day), []).append(notice)
    return known


def ted_numbers(db):
    """Map every notice number of the tenders from TED, old and new ones, to the saved tender."""
    found = {}
    for tender_id, raw, steps in db.execute(
        """SELECT d.tender_id, d.notice, d.history FROM notice_details d
        JOIN tenders t USING(tender_id) WHERE t.source != 'anac'"""
    ):
        numbers = [json.loads(raw).get("publication-number"), *(s.get("notice") for s in json.loads(steps))]
        found |= {number: tender_id for number in numbers if number}
        found[tender_id] = tender_id
    return found


def own_title(notice):
    """Reduce the buyer's own title to letters and digits, without "Italia – kind of work"."""
    title = " ".join(values(notice.get("notice-title")))
    return title_key({"notice-title": unescape(title).split(" – ", 2)[-1]})


def is_saved(notice, known):
    same = known.get((own_title(notice), deadlines(notice)[-1][:10]), [])
    return any(same_buyer(other, name) for other in same for name in values(notice["buyer-name"])[:1])


def plan(since, today):
    """List the parts to read as (first day, last day, day up to which everything is read then).

    After a long break the newest days come first, because their tenders are the ones still open.
    """
    if (today - since).days <= 2 * PART_DAYS:
        return [(start, end, end) for start, end in parts(since, today)]
    recent = today - timedelta(days=PART_DAYS)
    older = [(start, end, end) for start, end in parts(since, recent)]
    return [(recent, today, None), *older[:-1], (*older[-1][:2], today)]


def update(progress=None, limit=None):
    """Save new open tenders and the changes of saved ones, part by part.

    Returns the IDs as new and moved. ``complete`` is False when ANAC stopped answering
    on the way: the parts before are saved, and the next update goes on from there.
    After ``limit`` seconds the older parts wait for the next update.
    """
    stop = time.monotonic() + limit if limit else float("inf")
    with database(initialize=True) as db:
        create_table(db)
        since = first_day(db)
        # So the next update knows what is still missing, also when this one ends early.
        db.execute(
            "INSERT OR IGNORE INTO anac_read VALUES (1, ?)", ((since + timedelta(days=OVERLAP)).isoformat(),)
        )
        known, on_ted = saved_calls(db), ted_numbers(db)
    today, read = date.today(), 0
    result = dict(new=[], moved=[], complete=True)
    versions = {}
    with requests.Session() as session:
        if refused := site_rules.refusal(session, SEARCH, HEADERS, public_get):
            raise Refused(refused)
        planned = plan(since, today)
        for number, (start, end, read_until) in enumerate(planned):
            if number and time.monotonic() >= stop:
                logger.info(
                    "ANAC: %s of %s parts are left for the next update", len(planned) - number, len(planned)
                )
                break
            try:
                entries = fetch(session, start, end)
            except requests.RequestException as exc:
                if not number:
                    raise  # Nothing is saved yet, so this is a failure.
                logger.warning("ANAC stopped answering at %s: %s", start, exc)
                result["complete"] = False
                break
            read += len(entries)
            _save_part(entries, read_until, versions, known, on_ted, result)
            if progress:
                progress(number + 1, len(planned))
    logger.info("ANAC: %s notices read, %s new tenders", read, len(result["new"]))
    return result


def _save_part(entries, until, versions, known, on_ted, result):
    """Save the notices of one part. ``versions`` keeps the earlier notices of each tender."""
    touched = {}
    for entry in entries:
        found = versions.setdefault(entry["idAppalto"], {})
        found[entry["idAvviso"]] = (convert(entry), entry)
        touched[entry["idAppalto"]] = found
    # added_at() reads the time from this folder name.
    raw_file = ANAC_RAW_DIR / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") / "page_1.json"
    kept = dict(notices=[], original=[])
    with database(initialize=True) as db:
        saved = dict(
            db.execute("""SELECT d.procedure_id, d.tender_id FROM notice_details d
                JOIN tenders t USING(tender_id) WHERE t.source = 'anac'""")
        )
        published = dict(
            db.execute("SELECT tender_id, json_extract(notice, '$.\"publication-date\"') FROM notice_details")
        )
        for procedure, by_notice in touched.items():
            found = sorted(by_notice.values(), key=lambda pair: published_at(pair[1]))
            notices = [notice for notice, _ in found]
            latest = notices[-1]
            tender_id = saved.get(procedure)
            # TED does not give the CIG, so its tenders get it from here.
            for notice in notices:
                if same := on_ted.get(notice.get("ted-notice")):
                    save_codes(db, same, notice["cig"])
            if not tender_id:
                closing = deadlines(latest)
                # TED has the fuller notice, so those tenders come from there.
                if "ted-notice" in latest or not closing or not is_open(closing[-1]):
                    continue
                if is_saved(latest, known):
                    continue
                tender_id = save_notice(db, latest, raw_file, queue=False, source="anac")
                if not tender_id:
                    continue
                result["new"].append(tender_id)
                kept["notices"].append(latest)
                kept["original"].append(found[-1][1])
            if (published.get(tender_id) or "") > latest["publication-date"]:
                continue  # An older notice, read after the newest one. It must not bring back the old deadline.
            if _save_details(db, tender_id, latest, notices) and tender_id not in (
                *result["new"],
                *result["moved"],
            ):
                result["moved"].append(tender_id)
        if kept["notices"]:
            raw_file.parent.mkdir(parents=True)
            raw_file.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")
        if until:
            db.execute("INSERT OR REPLACE INTO anac_read VALUES (1, ?)", (until.isoformat(),))


def _save_details(db, tender_id, notice, versions):
    """Store the newest official data. Returns True when the deadline moved."""
    # The first lot can change, but the ID of a saved tender stays.
    save_codes(db, tender_id, notice["cig"])
    notice = {key: value for key, value in notice.items() if key not in ("BT-15-Lot", "links", "cig")}
    notice["publication-number"] = tender_id
    before = saved_history(db, tender_id)
    steps = history(versions, before)
    db.execute(
        "INSERT OR REPLACE INTO notice_details VALUES (?,?,?,?,?)",
        (
            tender_id,
            notice["procedure-identifier"],
            json.dumps(notice, ensure_ascii=False),
            json.dumps(steps, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )
    save_summary(db, tender_id, notice, steps)
    return bool(before) and before[-1]["deadline"] != steps[-1]["deadline"]


def main():
    """Run this command with the options provided in the terminal."""
    argparse.ArgumentParser(description=__doc__).parse_args()
    result = update(lambda done, total: print(f"{done} of {total} parts read", end="\r", flush=True))
    print(f"\n{len(result['new'])} new tenders from ANAC. `collect --pending-only` gets their documents.")
    if not result["complete"]:
        print("ANAC stopped answering. The next run goes on from there.")
    with database(read_only=True) as db:
        for tender_id in result["moved"]:
            print(f"Deadline moved: {tender_id} — {describe_history(saved_history(db, tender_id))}")
