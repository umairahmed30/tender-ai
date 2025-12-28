"""Collect and refresh tender documents from the terminal.

This is the operational entry point: it retries failed tenders, collects a
fresh batch, rechecks previously successful tenders for updated documents,
and regenerates the coverage report. Run it once or daily with --daily.
"""

import argparse
import hashlib
import json
import logging
import os
import time
from pathlib import Path

from tender_ai.core.config import DB_PATH, PROJECT_ROOT
from tender_ai.database.connection import database
from tender_ai.downloader.collect_batch import collect, run_batch
from tender_ai.downloader.tender_directory import notice_context
from tender_ai.reports.check_documents import coverage

logger = logging.getLogger(__name__)


def previous_buyers():
    """Return tenders whose buyer documents were collected successfully."""
    with database(initialize=True) as db:
        return db.execute("""
            SELECT tender_id, doc_urls, local_paths, raw_path FROM tenders
            WHERE download_status IN ('buyer_docs_only', 'ted_and_buyer_docs')
        """).fetchall()


def refresh():
    """Retry, collect, recheck, and report in one pass."""
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    previous = previous_buyers()

    # A small retry pass first, then a normal mixed batch.
    retries = run_batch(2, retry=True)
    rows = retries + run_batch(10)

    changes, issues = [], []
    for tid, raw, saved, raw_path in previous:
        links = json.loads(raw or "{}")
        paths = json.loads(saved or "[]")

        # Hash existing files so replaced/changed documents can be reported.
        before = {}
        for p in paths:
            if Path(p).is_file():
                before[p] = hashlib.sha256(Path(p).read_bytes()).digest()

        # Re-run collection; unchanged downloads are served from cache.
        result = collect(tid, links, notice_context(raw_path, tid))
        if result["status"] != "buyer_docs_only":
            issues.append(tid + ": " + result["status"])
        for p in result["files"]:
            if before.get(p) != hashlib.sha256(Path(p).read_bytes()).digest():
                changes.append(tid + " — " + Path(p).name)
            if p not in paths:
                paths.append(p)
        if result.get("notice_pdf") and result["notice_pdf"] not in paths:
            paths.append(result["notice_pdf"])
        with database() as db:
            db.execute(
                "UPDATE tenders SET local_paths=?, download_status=? WHERE tender_id=?",
                (json.dumps(paths), result["status"], tid),
            )

    # Refresh the CSV report after all state changes.
    coverage()
    saved = sum(bool(row["files"]) for row in rows)
    print(f"Processed {len(rows)} notice attempts. Found buyer documents in {saved}.")
    print(f"Rechecked {len(previous)} previously collected tenders.")
    for item in changes:
        print(f"Updated {item}")
    for issue in issues:
        print(f"Needs attention: {issue}")


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--daily", action="store_true", help="Repeat every 24 hours while this command is running"
    )
    args = parser.parse_args()

    # Always run from the project root, regardless of the caller's cwd.
    os.chdir(PROJECT_ROOT)
    while True:
        try:
            refresh()
        except Exception as exc:
            # In daily mode one bad portal should not stop the loop.
            if not args.daily:
                raise
            logger.error("Refresh interrupted: %s", exc)
        if not args.daily:
            return
        time.sleep(86400)


if __name__ == "__main__":
    main()
