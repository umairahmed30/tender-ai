"""Read newly saved documents, so rules and answers can use them.

Reading a scan can take minutes. The API therefore starts it in the background
and one file at a time, while the daily refresh calls it directly.
"""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tender_ai.collector.by_hand import remove_document
from tender_ai.collector.file_choice import added_by_hand, readable_name
from tender_ai.database.connection import database
from tender_ai.database.pages import create_pages
from tender_ai.documents.document_text import ERRORS, SUPPORTED, extract_pages
from tender_ai.rag.ask import create_source_index, files_fingerprint

logger = logging.getLogger(__name__)


def _documents(db, tender_id):
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()
    paths = json.loads(row[0] or "[]") if row else []
    return [path for path in paths if Path(path).suffix.lower() in SUPPORTED]


def unread(db, tender_id):
    """List saved documents without stored text."""
    create_pages(db)
    done = {
        row[0]
        for row in db.execute("SELECT DISTINCT path FROM document_pages WHERE tender_id=?", (tender_id,))
    }
    return [path for path in _documents(db, tender_id) if path not in done]


def read_new_documents(tender_id):
    """Store the text of documents that were not read yet. Returns problems to show.

    A file added by a person is removed again when it cannot be opened: it would
    block every question about this tender.
    """
    with database(initialize=True) as db:
        waiting = unread(db, tender_id)
    problems = []
    for path in waiting:
        name = readable_name(path)
        try:
            pages = extract_pages(path)
        except ERRORS as exc:
            if not Path(path).exists() and added_by_hand(path):
                continue  # Removed by the person while it was waiting.
            logger.warning("Could not read %s: %s", path, exc)
            if added_by_hand(path):
                remove_document(tender_id, Path(path).name)
                problems.append(f"{name} could not be opened, so it was not kept. Try saving it as a PDF.")
            else:
                problems.append(f"{name} could not be read.")
            continue
        empty = sum(not page.text.strip() for page in pages)
        if empty:
            problems.append(f"{name}: no text found on {empty} of {len(pages)} pages.")
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            # The file may have been removed while it was being read.
            if path in _documents(db, tender_id):
                db.executemany(
                    "INSERT OR REPLACE INTO document_pages VALUES (?, ?, ?, ?)",
                    [(tender_id, path, page.number, page.text) for page in pages],
                )
    _finish(tender_id)
    return problems


def _finish(tender_id):
    """Forget text of files that are gone and note that the rest is up to date."""
    with database() as db:
        create_source_index(db)
        documents = _documents(db, tender_id)
        if unread(db, tender_id) or not documents:
            return
        try:
            fingerprint = files_fingerprint([Path(path) for path in documents])
        except ValueError as exc:
            logger.warning("%s", exc)
            return
        marks = ",".join("?" * len(documents))
        db.execute(
            f"DELETE FROM document_pages WHERE tender_id=? AND path NOT IN ({marks})", (tender_id, *documents)
        )
        db.execute("INSERT OR REPLACE INTO page_source_index VALUES (?, ?)", (tender_id, fingerprint))


class Reader:
    """Read tenders one after another in the background and remember their problems."""

    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reader")
        self._lock = threading.Lock()
        self._waiting = {}
        self._problems = {}

    def start(self, tender_id):
        with self._lock:
            if not self._waiting.get(tender_id):
                self._problems[tender_id] = []
            self._waiting[tender_id] = self._waiting.get(tender_id, 0) + 1
        return self._pool.submit(self._read, tender_id)

    def _read(self, tender_id):
        try:
            problems = read_new_documents(tender_id)
        except Exception:
            logger.exception("Reading %s failed", tender_id)
            problems = ["The documents could not be read. Press “Read again” to retry."]
        with self._lock:
            self._problems[tender_id] += problems
            self._waiting[tender_id] -= 1

    def state(self, tender_id):
        """Return (still reading, problems found so far)."""
        with self._lock:
            return bool(self._waiting.get(tender_id)), list(self._problems.get(tender_id, []))


reader = Reader()
