"""Add official TED data to every saved tender.

Many buyer sites cannot be read automatically, but TED publishes structured
data for each notice through a public API. This module stores the current
deadline, value, duration and requirements, follows later versions of the same
procedure, and gives tenders without buyer files a short summary of the notice.
"""

import argparse
import json
import logging
import time
from datetime import date, datetime, timedelta, timezone

from tender_ai.database.connection import database
from tender_ai.database.notice_summary import save_summary, unique
from tender_ai.database.notices import (
    create_table,
    deadlines,
    describe_history,
    is_open,
    same_tender,
    saved_history,
    title_key,
)
from tender_ai.ted.client import post_search
from tender_ai.ted.fetch_notices import ingest_ted

logger = logging.getLogger(__name__)

# New tenders are looked for among the open ones published in this many days.
PUBLISHED = 90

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


# How many tenders one search asks for. A page holds 100 results, so this usually needs one request.
BATCH = 90
# An update that follows soon after another does not ask for the same data again.
FRESH_HOURS = 3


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
        notices = post_search(body).json().get("notices", [])
        found.extend(notices)
        time.sleep(1.5)
        if len(notices) < 100:
            return found
        page += 1


def quoted(items):
    return " ".join(json.dumps(item) for item in items)


def search_all(field, items, progress=None):
    """Search for many values. TED may reject a very long search, and then it is sent in two halves."""
    waiting = [items[start : start + BATCH] for start in range(0, len(items), BATCH)]
    while waiting:
        if progress:
            progress(len(items) - sum(map(len, waiting)))
        batch = waiting.pop(0)
        try:
            yield from search(f"{field} IN ({quoted(batch)})")
        except ValueError:
            if len(batch) == 1:
                raise
            half = len(batch) // 2
            waiting[:0] = [batch[:half], batch[half:]]


def update(db, tender_ids=None, progress=None):
    """Refresh TED data. Return the IDs updated, missing and with a moved deadline."""
    create_table(db)
    if tender_ids is None:
        tender_ids = [
            row[0]
            for row in db.execute("SELECT tender_id FROM tenders WHERE source != 'anac' ORDER BY tender_id")
        ]
    procedures, single = {}, {}
    # Every tender is asked for twice: its own notice, and all notices of its procedure.
    show = progress or (lambda *_step: None)
    both = 2 * len(tender_ids)
    for notice in search_all("publication-number", tender_ids, lambda done: show(done, both)):
        tid = notice["publication-number"]
        single[tid] = notice
        if notice.get("procedure-identifier"):
            procedures[tid] = notice["procedure-identifier"]
    versions = {}
    asked = sorted(set(procedures.values()))
    for notice in search_all(
        "procedure-identifier", asked, lambda done: show(both - len(asked) + done, both)
    ):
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
        result["written"] += save_summary(db, tid, latest, steps)
        result["updated"].append(tid)
    db.commit()
    return result


def recently_updated(db):
    """Return the tenders whose TED data is only a few hours old."""
    since = (datetime.now(timezone.utc) - timedelta(hours=FRESH_HOURS)).isoformat(timespec="seconds")
    return {
        row[0] for row in db.execute("SELECT tender_id FROM notice_details WHERE updated_at > ?", (since,))
    }


def add_notices(count, progress=None):
    """Save recent notices, keeping only the newest version of each procedure."""
    with database(initialize=True) as db:
        create_table(db)
        # Procedures are only known after an update, so complete older tenders first.
        unknown = [
            row[0]
            for row in db.execute(
                "SELECT tender_id FROM tenders WHERE source != 'anac' "
                "AND tender_id NOT IN (SELECT tender_id FROM notice_details)"
            )
        ]
        if unknown:
            logger.info("Getting the TED details of %s tenders", len(unknown))
            update(db, unknown, progress)
        seen = {
            (row[0], title_key(json.loads(row[1])))
            for row in db.execute("SELECT procedure_id, notice FROM notice_details")
        }

    def accept(notice):
        procedure = notice.get("procedure-identifier")
        key = (procedure, title_key(notice))
        if key in seen or not deadlines(notice) or not is_open(deadlines(notice)[-1]):
            return False
        if procedure:
            seen.add(key)
        return True

    today = date.today()
    query = (
        "buyer-country = ITA AND notice-type IN (cn-standard cn-social) "
        f"AND publication-date >= {today - timedelta(days=PUBLISHED):%Y%m%d} "
        f"AND deadline-receipt-tender-date-lot >= {today:%Y%m%d} SORT BY publication-number DESC"
    )
    new = ingest_ted(query, max_pages=100, limit=100, target=count, accept=accept, progress=progress)
    with database() as db:
        # `collect --pending-only` then visits their buyers.
        db.executemany(
            "UPDATE tenders SET download_status='pending' WHERE tender_id=?", [(tid,) for tid in new]
        )
    return new


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--add", type=int, default=0, help="First save up to this many new open tenders")
    args = parser.parse_args()
    if not 0 <= args.add <= 5000:
        parser.error("Choose between 0 and 5000 new tenders.")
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
