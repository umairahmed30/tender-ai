"""Keep the rules found in documents in the database.

Reading every document again after each restart takes many seconds. A saved result
is used only while the text and the code that reads it are unchanged.
"""

import json
import sqlite3

from tender_ai.extraction.requirements import RULES_VERSION, cached_requirements, known, pages_key, remember


def create_rules(db):
    db.execute("""CREATE TABLE IF NOT EXISTS found_rules (
        tender_id TEXT PRIMARY KEY, version TEXT NOT NULL, key TEXT NOT NULL, rules TEXT NOT NULL)""")


def load_rules(db):
    """Load saved results that are not in memory yet. Returns the key saved for each tender."""
    try:
        saved = dict(
            db.execute("SELECT tender_id, key FROM found_rules WHERE version=?", (RULES_VERSION,)).fetchall()
        )
    except sqlite3.OperationalError:
        return {}
    for tender_id, key in saved.items():
        if not known(key):
            row = db.execute(
                "SELECT rules FROM found_rules WHERE tender_id=? AND key=?", (tender_id, key)
            ).fetchone()
            if row:
                remember(key, json.loads(row[0]))
    return saved


def save_rules(db, found):
    """Save the rules of several tenders, given as {tender ID: pages}."""
    create_rules(db)
    db.executemany(
        "INSERT OR REPLACE INTO found_rules VALUES (?, ?, ?, ?)",
        [
            (
                tender_id,
                RULES_VERSION,
                pages_key(pages),
                json.dumps(cached_requirements(pages), ensure_ascii=False),
            )
            for tender_id, pages in found.items()
        ],
    )


def try_save_rules(db, found):
    """Save when the database is free. A search must not wait for a running update."""
    if not found:
        return
    waiting = db.execute("PRAGMA busy_timeout").fetchone()[0]
    try:
        db.execute("PRAGMA busy_timeout=300")
        save_rules(db, found)
    except sqlite3.OperationalError:
        pass  # Busy or opened for reading only. The next search or update saves them.
    finally:
        db.execute(f"PRAGMA busy_timeout={int(waiting)}")
