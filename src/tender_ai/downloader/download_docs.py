"""Download the documents attached to ingested tenders.

This module is the command-line entry point for document collection. It reads
tender rows from SQLite, delegates the actual portal discovery to
collect_batch.collect(), and records which files were saved. It also supports
saving a TED notice PDF that was downloaded manually in a browser when TED
asks for human verification.
"""

import argparse
import json
import pathlib
import sqlite3

from tender_ai.core.config import DOCS_DIR
from tender_ai.database.connection import database
from tender_ai.database.notices import buyer_files
from tender_ai.downloader.collect_batch import collect
from tender_ai.downloader.notice_pdf import safe_folder
from tender_ai.downloader.tender_directory import notice_context


def download_batch(limit: int = 120, tender_id: str | None = None):
    """Process unresolved tenders and persist the collection results."""
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    with database() as conn:
        # Pick work: one explicit tender, or the next queued/pending/failed ones.
        sql = "SELECT tender_id, doc_urls, raw_path, local_paths, download_status FROM tenders"
        params: list[object] = []
        if tender_id:
            sql += " WHERE tender_id = ?"
            params.append(tender_id)
        else:
            sql += """ WHERE download_status IN ('pending','failed','batch_queued')
                       OR (download_status IN ('ted_pdf_only','needs_verification') AND doc_urls LIKE '%piattaforma.asmecomm.it%')"""
        # Known ASMECOMM pages first, then brand-new notices, then older work.
        sql += " ORDER BY (doc_urls LIKE '%piattaforma.asmecomm.it%') DESC, (download_status = 'pending') DESC, rowid LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()

        print(f"Starting PDF download for {len(rows)} tender(s)...\n")

        for tender_id, doc_urls_raw, raw_path, local_paths, previous_status in rows:
            # The raw TED notice supplies the subject/buyer/deadline context that
            # directory websites need for matching.
            result = collect(tender_id, json.loads(doc_urls_raw or "{}"), notice_context(raw_path, tender_id))

            # Merge newly found files with paths already recorded for this tender.
            paths = json.loads(local_paths or "[]")
            paths = (buyer_files(paths) if result["files"] else paths) + result["files"]
            if result["notice_pdf"]:
                paths.append(result["notice_pdf"])
            status = result["status"]
            # Remember that both TED and buyer files are available.
            if status == "buyer_docs_only" and (
                result["notice_pdf"] or previous_status in ("ted_pdf_only", "ted_and_buyer_docs")
            ):
                status = "ted_and_buyer_docs"
            conn.execute(
                "UPDATE tenders SET local_paths=?, download_status=? WHERE tender_id=?",
                (json.dumps(list(dict.fromkeys(paths))), status, tender_id),
            )
            conn.commit()
            for detail in result["details"]:
                print(detail)
            print(f"[{status}] {tender_id}: {len(result['files'])} buyer documents retrieved")

        # Summary of all tender states after the batch.
        stats = dict(
            conn.execute("SELECT download_status, COUNT(*) FROM tenders GROUP BY download_status").fetchall()
        )
        print("\nFinal Step 1 TED Stats:", stats)


def main():
    """Run the command from the project root."""
    parser = argparse.ArgumentParser(description="Download TED notice PDFs and linked buyer PDFs.")
    parser.add_argument("--limit", type=int, default=120, help="Maximum number of tenders to process.")
    parser.add_argument("--tender-id", help="Process one tender only, for a focused diagnostic run.")
    parser.add_argument(
        "--import-pdf", type=pathlib.Path, help="Save a notice PDF downloaded in your browser."
    )
    args = parser.parse_args()

    # Manual escape hatch: TED sometimes blocks automated downloads with a
    # human-verification page. The user can download the PDF in a browser and
    # register it here without rerunning the scraper.
    if args.import_pdf:
        if not args.tender_id:
            parser.error("--import-pdf requires --tender-id")
        try:
            data = args.import_pdf.read_bytes()
            # Basic integrity check: PDF signature plus end-of-file marker.
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
                parser.error("Choose a complete PDF downloaded from TED.")
            with database() as conn:
                row = conn.execute(
                    "SELECT download_status FROM tenders WHERE tender_id = ?", (args.tender_id,)
                ).fetchone()
                if not row or row[0] not in ("pending", "failed", "needs_verification"):
                    parser.error("Choose an existing tender that still needs its notice PDF.")
                dest = DOCS_DIR / safe_folder(args.tender_id) / "ted_notice.pdf"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                conn.execute(
                    "UPDATE tenders SET local_paths = ?, download_status = 'ted_pdf_only' WHERE tender_id = ?",
                    (json.dumps([str(dest)]), args.tender_id),
                )
            print(f"Saved {dest} and recorded it in the database.")
        except (OSError, sqlite3.Error) as exc:
            parser.error(str(exc))
        raise SystemExit(0)
    download_batch(limit=args.limit, tender_id=args.tender_id)


if __name__ == "__main__":
    main()
