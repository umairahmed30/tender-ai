"""Update everything in one pass: new tenders, deadlines, documents and their text.

Run it once, or let ``schedule`` run it every morning. Every step is separate:
when one site or service fails, the others still run and the problem is listed.
"""

import argparse
import json
import logging
import os
import time
import zlib
from datetime import date, timedelta
from pathlib import Path

import requests

from tender_ai.anac import market
from tender_ai.anac import notices as anac
from tender_ai.collector.batch import (
    collect,
    collect_many,
    forget_old_text,
    report_changes,
    run_batch,
)
from tender_ai.collector.file_choice import added_by_hand
from tender_ai.core.config import BACKEND_DIR, TED_SEARCH_URL
from tender_ai.database.connection import database
from tender_ai.database.notices import (
    add_files,
    buyer_files,
    create_table,
    describe_history,
    latest_deadlines,
    rome_now,
    saved_history,
)
from tender_ai.services import alerts, backup, bids, runs
from tender_ai.services.coverage import coverage
from tender_ai.services.fit import fits
from tender_ai.services.prepare import prepare_answers, prepare_rules, prepare_rules_of
from tender_ai.services.reading import UpdateReader, unread
from tender_ai.ted.notice_details import add_notices, recently_updated, update

logger = logging.getLogger(__name__)

# TED has about 1,800 open Italian tenders. This leaves room for all of them.
NEW_TENDERS = 3000
# Every new tender is visited once. A first update takes hours, later ones only have the new ones.
VISITS = 3000
# Tenders without files are visited again, because many buyers publish them later.
RETRIES = 300
# Tenders closing within SOON days are rechecked in every update, the others every EVERY days.
SOON = 7
EVERY = 3
STEPS = 14
# Minutes that the long steps may take. What is left waits for the next update, the least urgent last.
ANAC_MINUTES = 5
COLLECT_MINUTES = 10
RETRY_MINUTES = 2
RECHECK_MINUTES = 5
READ_MINUTES = 8
ANSWER_MINUTES = 3
# TED is asked about tenders until some days after their deadline, because a late notice can still move it.
FOLLOW_DAYS = 7


def previous_buyers():
    """Return open tenders with collected files, whatever their collection status.

    Most file sets stay under review because completeness cannot be proven.
    They still need rechecking, since buyers publish extensions and corrections.
    Tenders with only files added by hand are on sites we cannot collect from.
    """
    today = rome_now()[:10]
    with database(initialize=True) as db:
        latest = latest_deadlines(db)
        rows = db.execute("SELECT tender_id, doc_urls, local_paths, raw_path FROM tenders").fetchall()

    def collected(paths):
        return [path for path in buyer_files(json.loads(paths or "[]")) if not added_by_hand(path)]

    return [row for row in rows if collected(row[2]) and max(latest.get(row[0]) or ["9999"]) >= today]


def refresh_notices(progress=None):
    """Get official data for every open tender from TED. Returns the moved deadlines."""
    with database(initialize=True) as db:
        last = (date.fromisoformat(rome_now()[:10]) - timedelta(days=FOLLOW_DAYS)).isoformat()
        create_table(db)
        latest, fresh = latest_deadlines(db), recently_updated(db)
        ids = [
            row[0]
            for row in db.execute("SELECT tender_id FROM tenders WHERE source != 'anac' ORDER BY tender_id")
            if max(latest.get(row[0]) or ["9999"]) >= last and row[0] not in fresh
        ]
        return moves(db, update(db, ids, progress)["moved"])


def moves(db, tender_ids):
    return [f"{tid} — {describe_history(saved_history(db, tid))}" for tid in tender_ids]


def refresh_anac(progress=None):
    """Get new tenders and changes from ANAC. Returns the new IDs, the moved deadlines and if all was read."""
    result = anac.update(progress, ANAC_MINUTES * 60)
    with database(read_only=True) as db:
        return result["new"], moves(db, result["moved"]), result.get("complete", True)


def due(rows, moved=()):
    """Choose the tenders to visit again today.

    Tenders with a new official deadline are visited in every update, and so are the ones
    somebody is bidding for. Those that close soon are visited once a day, the others every
    three days, spread evenly over the days. The most urgent ones come first.
    """
    today = date.fromisoformat(rome_now()[:10])
    soon = (today + timedelta(days=SOON)).isoformat()
    moved = {line.split(" — ")[0] for line in moved}
    with database(initialize=True) as db:
        create_checks(db)
        latest = latest_deadlines(db)
        bidding = bids.running(db)
        visited = dict(
            db.execute("""
                SELECT tender_id, MAX(day) FROM (
                    SELECT tender_id, checked_on AS day FROM buyer_checks UNION ALL
                    SELECT tender_id, substr(batch_id, 1, 4) || '-' || substr(batch_id, 5, 2)
                        || '-' || substr(batch_id, 7, 2) FROM collection_results
                ) GROUP BY tender_id
            """)
        )

    def is_due(tid):
        if tid in moved or tid in bidding:
            return True
        last = visited.get(tid) or ""
        if any(today.isoformat() <= day <= soon for day in latest.get(tid, [])):
            return last < today.isoformat()
        own_day = zlib.crc32(tid.encode()) % EVERY == today.toordinal() % EVERY
        return last <= (today - timedelta(days=1 if own_day else EVERY)).isoformat()

    return sorted(
        (row for row in rows if is_due(row[0])),
        key=lambda row: (
            row[0] not in moved and row[0] not in bidding,
            latest.get(row[0]) or ["9999"],
            row[0],
        ),
    )


def create_checks(db):
    db.execute("CREATE TABLE IF NOT EXISTS buyer_checks (tender_id TEXT PRIMARY KEY, checked_on TEXT)")


def recheck(rows, progress=None, time_limit=None, on_files=None, first=()):
    """Visit buyers again and return the files that are new or changed."""
    saved = {tid: json.loads(paths or "[]") for tid, _, paths, _ in rows}

    changes = []
    visits = collect_many(
        [(tid, links, raw_path) for tid, links, _, raw_path in rows],
        report_changes(saved, collect),
        time_limit,
        first,
    )
    for done, (tid, result) in enumerate(visits, 1):
        if result:
            _save_visit(tid, result, saved[tid])
            if on_files and result["changed"]:
                on_files(tid)
            changes.extend(f"{tid} — {Path(path).name}" for path in result["changed"])
            logger.info("%s of %s: %s, %s changed files", done, len(rows), tid, len(result["changed"]))
        if progress:
            progress(done, len(rows))
    return changes


def _save_visit(tid, result, saved):
    with database(initialize=True) as db:
        add_files(db, tid, result["files"], status=result["status"])
        if result.get("notice_pdf"):
            add_files(db, tid, [result["notice_pdf"]], keep_summary=True)
        forget_old_text(db, tid, result["changed"], saved)
        # A visit without files usually means a problem, so it is repeated in the next update.
        if result["files"]:
            create_checks(db)
            db.execute("INSERT OR REPLACE INTO buyer_checks VALUES (?, ?)", (tid, rome_now()[:10]))


def wanted():
    """Return the tenders that matter most: running bids and those that may fit a saved company."""
    with database(initialize=True) as db:
        found = bids.running(db)
        for company in alerts.companies(db):
            found |= {
                tid
                for tid, item in fits(db, company["id"]).items()
                if item["decision"] in ("shortlist", "review")
            }
        return found


def waiting_documents(first=()):
    """List the tenders with documents that were saved but not read: ``first`` ones, then the closest deadline."""
    with database(initialize=True) as db:
        latest = latest_deadlines(db)
        ids = [row[0] for row in db.execute("SELECT tender_id FROM tenders") if unread(db, row[0])]
    today = rome_now()[:10]
    last_day = {tid: max(latest.get(tid) or ["9999"]) for tid in ids}
    return sorted(ids, key=lambda tid: (last_day[tid] < today, tid not in first, last_day[tid], tid))


def read_rest(reader, progress=None):
    """Wait for the documents that are still being read."""
    return reader.finish(progress, READ_MINUTES * 60)


def collect_new(reader, first=(), progress=None):
    """Visit the buyers of new tenders. Documents that an earlier update did not get to are read meanwhile."""
    for tid in waiting_documents(first):
        reader.add(tid)
    return run_batch(
        VISITS,
        pending_only=True,
        progress=progress,
        time_limit=COLLECT_MINUTES * 60,
        on_files=reader.add,
        first=first,
    )


def check_companies(documents):
    with database(initialize=True) as db:
        bids.note_documents(db, documents)
        db.commit()
        return alerts.check_companies(db, documents)


def refresh(read_last=()):
    """Run every step once and save a short report for the web page.

    Documents are read in the background from the first visits on. ``read_last`` names the
    tenders whose documents may have ended the update before, so they wait until the rest is done.
    """
    started = rome_now()
    problems = []
    current = {"name": "", "number": 0, "steps": STEPS}

    def progress(done, total):
        runs.show(**current, done=done, total=total)

    def step(name, work, *args, **options):
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {name}…", flush=True)
        current.update(name=name, number=current["number"] + 1)
        runs.show(**current)
        try:
            return work(*args, **options) or []
        except Exception:
            # One broken step must not lose the work of the others or the report.
            logger.exception("%s failed", name)
            problems.append(f"{name} did not finish. The next update tries again.")
            return []

    step("Backing up", backup.make)
    # Choose the tenders to recheck first, so that new ones are not visited twice.
    previous = step("Finding open tenders", previous_buyers)
    new = step("Looking for new tenders on TED", add_notices, NEW_TENDERS, progress)
    moved = step("Checking deadlines", refresh_notices, progress)
    # After TED, because tenders that are saved from there are not taken again.
    found = step("Looking for new tenders on ANAC", refresh_anac, progress)
    more, changed, complete = found or ([], [], True)
    if not complete:
        problems.append(
            "ANAC stopped answering. What it gave is saved, and the next update goes on from there."
        )
    new, moved = new + more, moved + changed
    reader = UpdateReader(prepare_rules_of, read_last)
    first = set()
    try:
        first = wanted()
    except Exception:
        logger.exception("Could not choose the tenders that go first")
    collected = step("Collecting documents", collect_new, reader, first, progress)
    collected = collected + step(
        "Retrying earlier problems",
        run_batch,
        RETRIES,
        retry=True,
        progress=progress,
        time_limit=RETRY_MINUTES * 60,
        on_files=reader.add,
        first=first,
    )
    changes = step(
        "Checking buyers for changes",
        lambda: recheck(due(previous, moved), progress, RECHECK_MINUTES * 60, reader.add, first),
    )
    unreadable = step("Reading documents", read_rest, reader, progress)
    step("Finding rules in documents", prepare_rules)
    step("Preparing answers", prepare_answers, progress, first, ANSWER_MINUTES * 60)
    step("Reading past results and early notices", market.update, progress)
    documents = {row["tender_id"] for row in collected if row["changed"]}
    documents |= {change.split(" — ")[0] for change in changes}
    news = step("Checking your companies and bids", check_companies, documents)
    step("Writing the coverage report", coverage)

    result = dict(added=len(new), moved=len(moved), documents=len(documents), problems=problems)
    with database(initialize=True) as db:
        runs.save(db, started, result)
    # The result is saved, so the documents that are still open do not hold up anybody.
    runs.show("Reading documents", STEPS, STEPS)
    reader.close()
    runs.forget_progress()

    with database(initialize=True) as db:
        waiting = bids.unread(db)
    if waiting:
        print(f"{waiting} of your bids changed. See the page My bids.")
    print(
        f"{len(new)} new tenders, {len(moved)} moved deadlines, new documents for {len(documents)} tenders."
    )
    for title, items in (("Deadline moved", moved), ("Updated", changes), ("Could not read", unreadable)):
        for item in items:
            print(f"{title}: {item}")
    for name, counts in news:
        print(f"{name}: {alerts.summary(counts)}")
    for problem in problems:
        print(problem)


def wait_for_network(tries=6, pause=20):
    """Give a computer that just started up to two minutes to get online."""
    for attempt in range(tries):
        try:
            requests.get(TED_SEARCH_URL, timeout=15)
            return True
        except requests.RequestException:
            if attempt + 1 < tries:
                time.sleep(pause)
    logger.warning("TED cannot be reached. Trying the other steps anyway.")
    return False


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--daily", action="store_true", help="Repeat every 24 hours while this command is running"
    )
    args = parser.parse_args()

    # Always run from the backend folder, regardless of the caller's cwd.
    os.chdir(BACKEND_DIR)
    while True:
        with runs.only_one(wait=3) as free:
            if free:
                cut = runs.cut_off()
                if cut:
                    print(
                        f"The update before this one ended by itself during step {cut['number']}: {cut['name']}."
                        " The computer may have been turned off, or it ran out of memory."
                    )
                # One of these documents may have ended it, so they are read after everything else.
                read_last = runs.was_reading()
                runs.forget_progress()
                wait_for_network()
                refresh(read_last)
            else:
                print("Another update is already running.")
                if not args.daily:
                    raise SystemExit(1)
        if not args.daily:
            return
        time.sleep(86400)
