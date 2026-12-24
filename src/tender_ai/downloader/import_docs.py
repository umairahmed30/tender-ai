"""Add bidding documents that a person downloaded in their own browser.

Some buyer sites do not allow automated downloads. Save the files from the
tender page by hand, then register them here so extraction and search can use
them. Use --list to see which tenders have no documents and where to go.
"""

import argparse
import hashlib
import json
import shutil
import sqlite3
import zipfile
from pathlib import Path

from tender_ai.core.config import DOCS_DIR
from tender_ai.database.connection import database
from tender_ai.database.notices import buyer_files
from tender_ai.downloader.bid_files import extract_selected
from tender_ai.downloader.notice_pdf import safe_folder

FORMATS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".odt", ".ods", ".rtf", ".xml", ".txt", ".csv", ".p7m"}


def missing():
    """Return (tender ID, buyer, page) for tenders without saved documents."""
    with database(read_only=True) as db:
        rows = db.execute("SELECT tender_id, buyer, doc_urls, local_paths FROM tenders ORDER BY tender_id")
        found = []
        for tender_id, buyer, links, paths in rows:
            if buyer_files(json.loads(paths or "[]")):
                continue
            pages = json.loads(links or "{}").get("buyer_pages") or []
            pages = [pages] if isinstance(pages, str) else pages
            found.append((tender_id, buyer or "Unknown buyer", pages[0] if pages else "No buyer page"))
    return found


def save_files(sources, folder, report=print):
    """Copy files into the tender folder. Yields each saved path once."""
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for source in sources:
        files.extend(sorted(p for p in source.rglob("*") if p.is_file()) if source.is_dir() else [source])
    for source in files:
        extension = source.suffix.lower()
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if extension == ".zip":
            try:
                with zipfile.ZipFile(source) as bundle:
                    yield from extract_selected(bundle, folder, "manual-" + digest[:12], report)
            except (zipfile.BadZipFile, ValueError, RuntimeError) as exc:
                report(f"Skipped {source.name}: {exc}")
            continue
        if extension not in FORMATS:
            report(f"Skipped {source.name}: unsupported format")
            continue
        if extension == ".pdf" and not source.read_bytes().startswith(b"%PDF-"):
            report(f"Skipped {source.name}: not a complete PDF")
            continue
        dest = folder / f"manual-{source.name}"
        # Two different files can share a name, for example a corrected version.
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
            dest = folder / f"manual-{digest[:8]}-{source.name}"
        if not dest.exists():
            shutil.copyfile(source, dest)
        yield dest


def import_documents(tender_id, sources, report=print):
    """Save files for a known tender and record their paths in the database."""
    with database() as db:
        row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()
        if not row:
            raise ValueError(f"Unknown tender ID {tender_id}")
        saved = list(dict.fromkeys(save_files(sources, DOCS_DIR / safe_folder(tender_id), report)))
        paths = json.loads(row[0] or "[]")
        paths = (buyer_files(paths) if saved else paths) + [str(path) for path in saved]
        db.execute(
            "UPDATE tenders SET local_paths=? WHERE tender_id=?",
            (json.dumps(list(dict.fromkeys(paths))), tender_id),
        )
    return saved


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*", help="Downloaded files, ZIPs or folders")
    parser.add_argument("--tender-id")
    parser.add_argument("--list", action="store_true", help="Show tenders without documents")
    args = parser.parse_args()
    if args.list:
        rows = missing()
        for tender_id, buyer, page in rows:
            print(f"{tender_id} | {buyer[:50]} | {page}")
        print(f"{len(rows)} tenders have no saved documents.")
        return
    if not args.tender_id or not args.files:
        parser.error("Supply --tender-id and at least one file or folder, or use --list")
    absent = [str(path) for path in args.files if not path.exists()]
    if absent:
        parser.error("Not found: " + ", ".join(absent))
    try:
        saved = import_documents(args.tender_id, args.files)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    for path in saved:
        print("Saved", path)
    print(f"{args.tender_id}: {len(saved)} documents imported")
    if not saved:
        raise SystemExit(1)
