"""Add official TED data to every saved tender.

Many buyer sites cannot be read automatically, but TED publishes structured
data for each notice through a public API. This module stores the current
deadline, value, duration and requirements, follows later versions of the same
procedure, and writes a short readable file for tenders without buyer files.
That file is a summary of the notice. It does not replace the buyer's documents.
"""

import argparse
import json
import logging
import time
from datetime import date, datetime, timedelta, timezone

import requests

from tender_ai.core.config import DOCS_DIR, TED_SEARCH_URL
from tender_ai.database.connection import database
from tender_ai.database.notices import (
    NOTICE_FILE,
    buyer_files,
    create_table,
    deadlines,
    describe_history,
    durations,
    is_open,
    same_tender,
    saved_history,
    title_key,
    values,
)
from tender_ai.downloader.collect_batch import works_unattended
from tender_ai.downloader.notice_pdf import safe_folder
from tender_ai.ingestion.ingest_ted import ingest_ted

logger = logging.getLogger(__name__)

FIELDS = [
    "publication-number",
    "publication-date",
    "notice-type",
    "procedure-identifier",
    "notice-identifier",
    "change-notice-version-identifier",
    "buyer-name",
    "notice-title",
    "description-proc",
    "title-lot",
    "description-lot",
    "deadline-receipt-tender-date-lot",
    "deadline-receipt-tender-time-lot",
    "public-opening-date-lot",
    "estimated-value-proc",
    "estimated-value-cur-proc",
    "estimated-value-lot",
    "framework-maximum-value-lot",
    "duration-period-value-lot",
    "duration-period-unit-lot",
    "contract-duration-start-date-lot",
    "contract-duration-end-date-lot",
    "selection-criterion-description-lot",
    "guarantee-required-lot",
    "guarantee-required-description-lot",
    "option-description-lot",
    "additional-information-lot",
    "award-criterion-type-lot",
    "classification-cpv",
    "place-of-performance",
    "document-url-lot",
    "submission-url-lot",
    "change-reason-description",
    "change-description",
]


def unique(field):
    return list(dict.fromkeys(values(field)))


def history(versions):
    """List the deadline in each published version, oldest first, without repeats."""
    steps = []
    for notice in versions:
        found = deadlines(notice)
        if found and (not steps or steps[-1]["deadline"] != found[-1]):
            steps.append(
                dict(
                    deadline=found[-1],
                    notice=notice["publication-number"],
                    published=str(notice.get("publication-date") or "")[:10],
                    reason=" ".join(unique(notice.get("change-reason-description"))),
                )
            )
    return steps


def euro(value):
    try:
        text = f"{float(value):,.2f}"
    except ValueError:
        return value
    return "€ " + text.replace(",", " ").replace(".", ",").replace(" ", ".")


def render(tender_id, notice, steps):
    """Write the notice as labelled lines that extraction and search can cite."""
    lines = [
        f"DATI UFFICIALI DELL'AVVISO TED (official TED notice data) — {tender_id}",
        "This is the public notice only. Read the buyer's full documents before bidding.",
        f"Latest published version: {notice['publication-number']}, "
        f"{str(notice.get('publication-date') or '')[:10]}",
        "",
    ]

    def add(label, items):
        lines.extend(f"{label}: {item}" for item in items)

    def italian(value):
        day = "/".join(reversed(value[:10].split("-")))
        return day + (f" ore {value[11:]}" if len(value) > 10 else "")

    add("Stazione appaltante (buyer)", unique(notice.get("buyer-name")))
    add("Oggetto dell'appalto (subject)", unique(notice.get("notice-title")))
    add("Descrizione (description)", unique(notice.get("description-proc")))
    lines.append("")
    add("Termine per la presentazione delle offerte", [italian(value) for value in deadlines(notice)])
    add(
        "Apertura delle offerte (opening)",
        [italian(v[:10]) for v in unique(notice.get("public-opening-date-lot"))],
    )
    currency = unique(notice.get("estimated-value-cur-proc"))
    if not currency or currency == ["EUR"]:
        add("Valore complessivo stimato", [euro(v) for v in unique(notice.get("estimated-value-proc"))])
        add(
            "Accordo quadro, massimo per lotto",
            [euro(v) for v in unique(notice.get("framework-maximum-value-lot"))],
        )
    add("CPV", unique(notice.get("classification-cpv")))
    add("Durata del contratto", durations(notice))
    add(
        "Inizio del contratto (start)",
        [italian(v[:10]) for v in unique(notice.get("contract-duration-start-date-lot"))],
    )
    add(
        "Fine del contratto (end)",
        [italian(v[:10]) for v in unique(notice.get("contract-duration-end-date-lot"))],
    )
    lines.append("")
    add("Lotto (lot)", unique(notice.get("title-lot")))
    add("Descrizione del lotto (lot description)", unique(notice.get("description-lot")))
    add(
        "Requisiti di partecipazione (eligibility)", unique(notice.get("selection-criterion-description-lot"))
    )
    # A "false" flag is often a data-entry default, so only a positive one is reported.
    if "true" in values(notice.get("guarantee-required-lot")):
        details = unique(notice.get("guarantee-required-description-lot")) or ["richiesta (required)"]
        add("Garanzia provvisoria (bid guarantee)", details)
    add("Opzioni (options)", unique(notice.get("option-description-lot")))
    add("Informazioni aggiuntive (additional information)", unique(notice.get("additional-information-lot")))
    links = unique(notice.get("document-url-lot")) + unique(notice.get("submission-url-lot"))
    add("Documenti presso (buyer page)", list(dict.fromkeys(links)))
    if len(steps) > 1:
        lines.extend(["", "Versioni pubblicate (published versions)"])
        lines.extend(
            f"{s['published']} · {s['notice']} · {s['deadline']} {s['reason']}".strip() for s in steps
        )
    return "\n".join(lines) + "\n"


def search(query):
    """Read every page of a TED search, staying within its fair-usage limits."""
    found, page = [], 1
    while True:
        # Without a unique order, results move between pages and some are never returned.
        body = {
            "query": f"{query} SORT BY publication-number DESC",
            "fields": FIELDS,
            "limit": 100,
            "page": page,
        }
        response = requests.post(TED_SEARCH_URL, json=body, timeout=60)
        if response.status_code == 400:
            raise ValueError(f"TED rejected the search: {response.text[:200]}")
        response.raise_for_status()
        notices = response.json().get("notices", [])
        found.extend(notices)
        time.sleep(1.5)
        if len(notices) < 100:
            return found
        page += 1


def quoted(items):
    return " ".join(json.dumps(item) for item in items)


def batches(items, size=30):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def update(db, tender_ids=None):
    """Refresh TED data. Return the IDs updated, missing and with a moved deadline."""
    create_table(db)
    if tender_ids is None:
        tender_ids = [row[0] for row in db.execute("SELECT tender_id FROM tenders ORDER BY tender_id")]
    procedures, single = {}, {}
    for batch in batches(tender_ids):
        for notice in search(f"publication-number IN ({quoted(batch)})"):
            tid = notice["publication-number"]
            single[tid] = notice
            if notice.get("procedure-identifier"):
                procedures[tid] = notice["procedure-identifier"]
    versions = {}
    for batch in batches(sorted(set(procedures.values()))):
        for notice in search(f"procedure-identifier IN ({quoted(batch)})"):
            versions.setdefault(notice.get("procedure-identifier"), []).append(notice)

    result = dict(updated=[], missing=[], moved=[], written=0)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for tid in tender_ids:
        if tid not in single:
            result["missing"].append(tid)
            continue
        found = same_tender(single[tid], versions.get(procedures.get(tid), []))
        # Later award notices share the procedure but have no offer deadline.
        calls = [n for n in found if deadlines(n)] or [single[tid]]
        calls.sort(
            key=lambda n: (str(n.get("publication-date"))[:10], int(n["publication-number"].split("-")[0]))
        )
        latest = {key: calls[-1][key] for key in FIELDS if key in calls[-1]}
        steps = history(calls)
        before = saved_history(db, tid)
        if before and steps and before[-1]["deadline"] != steps[-1]["deadline"]:
            result["moved"].append(tid)
        db.execute(
            "INSERT OR REPLACE INTO notice_details VALUES (?,?,?,?,?)",
            (
                tid,
                procedures.get(tid),
                json.dumps(latest, ensure_ascii=False),
                json.dumps(steps, ensure_ascii=False),
                now,
            ),
        )
        result["written"] += _save_file(db, tid, latest, steps)
        result["updated"].append(tid)
    db.commit()
    return result


def _save_file(db, tender_id, notice, steps):
    """Give a tender without buyer files a citable summary. Remove it once files arrive."""
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()
    paths = json.loads(row[0] or "[]")
    kept = buyer_files(paths)
    if not kept:
        dest = DOCS_DIR / safe_folder(tender_id) / NOTICE_FILE
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(render(tender_id, notice, steps), encoding="utf-8")
        kept = [str(dest)]
        written = 1
    else:
        written = 0
    if kept != paths:
        db.execute("UPDATE tenders SET local_paths=? WHERE tender_id=?", (json.dumps(kept), tender_id))
    return written


def add_notices(count):
    """Save recent notices, keeping only the newest version of each procedure."""
    with database(initialize=True) as db:
        create_table(db)
        # Procedures are only known after an update, so complete older tenders first.
        unknown = [
            row[0]
            for row in db.execute(
                "SELECT tender_id FROM tenders WHERE tender_id NOT IN (SELECT tender_id FROM notice_details)"
            )
        ]
        if unknown:
            update(db, unknown)
        seen = {
            (row[0], title_key(json.loads(row[1])))
            for row in db.execute("SELECT procedure_id, notice FROM notice_details")
        }
    unattended = set()

    def accept(notice):
        procedure = notice.get("procedure-identifier")
        key = (procedure, title_key(notice))
        if key in seen or not deadlines(notice) or not is_open(deadlines(notice)[-1]):
            return False
        if procedure:
            seen.add(key)
        if works_unattended(notice):
            unattended.add(notice.get("publication-number"))
        return True

    since = (date.today() - timedelta(days=30)).strftime("%Y%m%d")
    query = (
        "buyer-country = ITA AND notice-type = cn-standard "
        f"AND publication-date >= {since} SORT BY publication-number DESC"
    )
    new = ingest_ted(query, max_pages=100, limit=50, target=count, accept=accept)
    with database() as db:
        # `collect --pending-only` then visits only sites where collection usually works.
        db.executemany(
            "UPDATE tenders SET download_status=? WHERE tender_id=?",
            [("pending" if tid in unattended else "notice_only", tid) for tid in new],
        )
    return new


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--add", type=int, default=0, help="First save up to this many new open tenders")
    args = parser.parse_args()
    if not 0 <= args.add <= 1000:
        parser.error("Choose between 0 and 1000 new tenders.")
    if args.add:
        print(f"Added {len(add_notices(args.add))} new tenders.")
    with database(initialize=True) as db:
        result = update(db)
        for tid in result["moved"]:
            print(f"Deadline moved: {tid} — {describe_history(saved_history(db, tid))}")
        changed = sum(len(json.loads(r[0])) > 1 for r in db.execute("SELECT history FROM notice_details"))
    print(f"Official TED data saved for {len(result['updated'])} tenders.")
    print(f"{result['written']} of them have no buyer files and now have a notice summary.")
    print(f"{changed} tenders have changed their deadline at least once.")
    if result["missing"]:
        print("Not found on TED:", ", ".join(result["missing"]))


if __name__ == "__main__":
    main()
