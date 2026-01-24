"""Keep what was worked out from the saved notices, until one of them changes.

Decoding every notice takes a few tenths of a second, and each page of the web app needs it.
Triggers in the database count each change, also those of an update that runs in another
program, so an old result is never used.
"""

import os
import sqlite3
import threading
from collections import OrderedDict
from functools import wraps

VERSIONS = 2
_results, _lock = OrderedDict(), threading.RLock()


def _start_counting(db):
    """Add the counter and its triggers. Does nothing while another program is writing."""
    wait = db.execute("PRAGMA busy_timeout").fetchone()[0]
    db.execute("PRAGMA busy_timeout=0")
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE notice_changes (number INTEGER NOT NULL)")
        db.execute("INSERT INTO notice_changes VALUES (1)")
        for table, changes in (
            ("notice_details", ("INSERT", "UPDATE", "DELETE")),
            ("tenders", ("INSERT", "DELETE")),
        ):
            for change in changes:
                db.execute(
                    f"CREATE TRIGGER count_{table}_{change.lower()} AFTER {change} ON {table} "
                    "BEGIN UPDATE notice_changes SET number = number + 1; END"
                )
        db.commit()
    except sqlite3.OperationalError:
        db.rollback()
    finally:
        db.execute(f"PRAGMA busy_timeout={wait}")


def _version(db):
    """Name the current state of the notices, or return None when it cannot be known."""
    if db.in_transaction:
        return None  # Changes that are not saved yet could still be taken back.
    path = db.execute("PRAGMA database_list").fetchone()[2]
    if not path:
        return None
    try:
        number = db.execute("SELECT number FROM notice_changes").fetchone()[0]
    except sqlite3.OperationalError:
        _start_counting(db)
        return None
    # A restored backup is another file with an older number.
    return path, os.stat(path).st_ino, number


def kept(work):
    """Remember the result of ``work(db)``. Callers share it and must not change it."""

    @wraps(work)
    def wrapper(db):
        version = _version(db)
        if version is None:
            return work(db)
        # One request works it out, and others that arrive meanwhile wait for that result.
        with _lock:
            results = _results.setdefault(version, {})
            _results.move_to_end(version)
            while len(_results) > VERSIONS:
                _results.popitem(last=False)
            if work.__name__ not in results:
                results[work.__name__] = work(db)
            return results[work.__name__]

    return wrapper
