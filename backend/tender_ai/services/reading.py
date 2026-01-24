"""Read newly saved documents, so rules and answers can use them.

Reading a scan can take minutes. The API therefore starts it in the background
and one file at a time, while the daily refresh calls it directly.
"""

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tender_ai.collector.by_hand import remove_document
from tender_ai.collector.file_choice import added_by_hand, readable_name
from tender_ai.database.connection import database
from tender_ai.database.pages import create_pages
from tender_ai.documents.document_text import ERRORS, SUPPORTED, extract_pages
from tender_ai.rag.ask import create_source_index, files_fingerprint
from tender_ai.services import runs

logger = logging.getLogger(__name__)


def readers():
    """Say how many tenders to read side by side. A scan uses three programs, so this follows the free memory."""
    try:
        free = next(
            int(line.split()[1]) / 1e6
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemAvailable")
        )
    except (OSError, ValueError, StopIteration):
        return 2
    return max(1, min(4, int(free / 1.2), (os.cpu_count() or 2) // 2))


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


def read_new_documents(tender_id, stop=None):
    """Store the text of documents that were not read yet. Returns problems to show.

    When the event ``stop`` is set, the document that is open is finished and the others wait.

    A file added by a person is removed again when it cannot be opened: it would
    block every question about this tender.
    """
    with database(initialize=True) as db:
        waiting = unread(db, tender_id)
    problems = []
    for path in waiting:
        if stop and stop.is_set():
            break
        name = readable_name(path)
        try:
            version = Path(path).stat().st_mtime_ns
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
            # The file may have been removed or replaced while it was being read.
            if path in _documents(db, tender_id) and _version(path) == version:
                db.executemany(
                    "INSERT OR REPLACE INTO document_pages VALUES (?, ?, ?, ?)",
                    [(tender_id, path, page.number, page.text) for page in pages],
                )
    _finish(tender_id)
    return problems


def _version(path):
    return Path(path).stat().st_mtime_ns if Path(path).is_file() else None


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


class UpdateReader:
    """Read documents during an update, while the other steps wait for websites.

    The tenders being read are written to a file. When an update ends by itself, the next one
    knows which documents were open, and reads those last and one at a time.
    """

    def __init__(self, after, last=()):
        self._after = after  # Called with each tender ID once its documents are read.
        self._last = set(last)
        self._pool = ThreadPoolExecutor(readers(), thread_name_prefix="reader")
        self._lock = threading.Lock()
        self._open = set()
        self._stop = threading.Event()
        self._jobs = []

    def add(self, tender_id):
        if tender_id not in self._last:
            self._jobs.append(self._pool.submit(self._read, tender_id))

    def _read(self, tender_id):
        """Read one tender, and show meanwhile that it is being read."""
        with self._lock:
            self._open.add(tender_id)
            runs.note_reading(self._open)
        logger.info("Reading %s", tender_id)
        try:
            problems = read_new_documents(tender_id, self._stop)
            self._after(tender_id)
            return [f"{tender_id}: {problem}" for problem in problems]
        finally:
            with self._lock:
                self._open.discard(tender_id)
                runs.note_reading(self._open)

    def finish(self, progress=None, limit=None):
        """Wait until everything is read, or until the time is over. Returns the problems found.

        Documents that are open then are still finished, but nobody waits for them. See close().
        """
        end = time.monotonic() + limit if limit else float("inf")
        problems = []
        for done, job in enumerate(self._jobs, 1):
            try:
                problems += job.result(None if limit is None else max(0, end - time.monotonic()))
            except TimeoutError:
                left = sum(not other.done() for other in self._jobs)
                logger.info("%s tenders are left to read in the next update", left)
                self._stop.set()
                break
            except Exception:
                logger.exception("Reading failed")
            if progress:
                progress(done, len(self._jobs))
        self._pool.shutdown(wait=False, cancel_futures=True)
        return problems

    def close(self):
        """Wait for the open documents, and then read the ones that may have ended an update before."""
        self._pool.shutdown()
        self._stop.clear()
        for tender_id in sorted(self._last):
            try:
                self._read(tender_id)
            except Exception:
                logger.exception("Reading %s failed", tender_id)


class Reader:
    """Read tenders one after another in the background and remember their problems."""

    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reader")
        self._lock = threading.Lock()
        self._waiting = {}
        self._problems = {}

    def start(self, tender_id):
        """Put a tender in line for reading."""
        with self._lock:
            if not self._waiting.get(tender_id):
                self._problems[tender_id] = []
            self._waiting[tender_id] = self._waiting.get(tender_id, 0) + 1
        return self._pool.submit(self._read, tender_id)

    def _read(self, tender_id):
        """Read one tender and remember its problems for the page."""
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
