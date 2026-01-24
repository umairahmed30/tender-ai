"""Keep one update running at a time and remember what each one did."""

import fcntl
import json
import logging
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager

from tender_ai.core.config import BACKEND_DIR, DATA_DIR
from tender_ai.database.notices import rome_now

logger = logging.getLogger(__name__)
LOCK = DATA_DIR / "refresh.lock"
LOG = DATA_DIR / "refresh.log"


@contextmanager
def only_one(wait=0):
    """Hold the update lock. Yields False when another update still holds it after ``wait`` seconds.

    The system frees the lock when a process ends, even after a crash.
    """
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a") as handle:
        limit = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= limit:
                    yield False
                    return
                time.sleep(0.1)
        yield True


def running():
    if not LOCK.exists():
        return False
    with only_one() as free:
        return not free


def start():
    """Start an update as a separate process, so it survives an API restart."""
    if running():
        return False
    note("An update was started from the app.")
    with LOG.open("ab") as log:
        subprocess.Popen(
            [sys.executable, str(BACKEND_DIR / "tender.py"), "refresh"],
            cwd=BACKEND_DIR,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    # Wait until it holds the lock, so that the page can follow it.
    for _ in range(50):
        if running():
            break
        time.sleep(0.2)
    return True


def stop():
    """End the running update. Finished visits are saved, so the next update goes on from there."""
    # A running update writes its own process number, see show().
    step = progress() or {}
    process = step.get("pid") if running() else None
    if not process:
        return False
    try:
        os.kill(process, signal.SIGTERM)
    except ProcessLookupError:
        return False
    for _ in range(25):
        if not running():
            break
        time.sleep(0.2)
    note(f"The update was stopped from the app during step {step['number']}: {step['name']}.")
    _write(step | {"by_hand": True})
    return True


def note(text):
    """Add a line with the time to the log, so that it tells why an update began or ended."""
    try:
        with LOG.open("a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError as exc:
        logger.warning("Could not write to the log: %s", exc)


def _progress_file():
    return LOCK.with_name("refresh-progress.json")


def show(name, number, steps, done=None, total=None):
    """Tell the web page which step is running and, where known, how far it is."""
    _write(dict(name=name, number=number, steps=steps, done=done, total=total, pid=os.getpid()))


def _write(step):
    file, text = _progress_file(), json.dumps(step)
    try:
        # Replacing the file in one go means that nobody reads half of it.
        new = file.with_suffix(".new")
        new.write_text(text, encoding="utf-8")
        new.replace(file)
    except OSError as exc:
        logger.warning("Could not save the progress: %s", exc)


def progress():
    """Return the step that an update is at, or was at when it was cut off. None after a complete one."""
    try:
        return json.loads(_progress_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cut_off():
    """Return the step where the last update ended by itself, or None when it finished or a person stopped it."""
    step = progress()
    return step if step and not step.get("by_hand") else None


def forget_progress():
    _progress_file().unlink(missing_ok=True)
    _reading_file().unlink(missing_ok=True)


def _reading_file():
    return LOCK.with_name("refresh-reading.json")


def note_reading(tender_ids):
    """Remember whose documents are open now."""
    try:
        _reading_file().write_text(json.dumps(sorted(tender_ids)), encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not save what is being read: %s", exc)


def was_reading():
    """Return the tenders whose documents were open when the last update ended by itself."""
    try:
        return json.loads(_reading_file().read_text(encoding="utf-8")) if cut_off() else []
    except (OSError, ValueError):
        return []


def create_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS refresh_runs (
        started_at TEXT PRIMARY KEY, finished_at TEXT NOT NULL, result TEXT NOT NULL)""")


def save(db, started_at, result):
    create_table(db)
    db.execute(
        "INSERT OR REPLACE INTO refresh_runs VALUES (?, ?, ?)",
        (started_at, rome_now(), json.dumps(result, ensure_ascii=False)),
    )


def last(db):
    """Return the newest finished update, or None."""
    create_table(db)
    row = db.execute(
        "SELECT started_at, finished_at, result FROM refresh_runs ORDER BY started_at DESC LIMIT 1"
    ).fetchone()
    return {"started_at": row[0], "finished_at": row[1], **json.loads(row[2])} if row else None
