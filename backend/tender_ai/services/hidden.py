"""Tenders that a person does not want to see again. Nothing is deleted, and it can be undone."""

from tender_ai.database.notices import rome_now
from tender_ai.services.bids import create_bids


def create_hidden(db):
    db.execute("CREATE TABLE IF NOT EXISTS hidden_tenders (tender_id TEXT PRIMARY KEY, at TEXT NOT NULL)")


def hidden(db):
    """Return the IDs of the hidden tenders. One that is being followed always shows."""
    create_hidden(db)
    create_bids(db)
    rows = db.execute(
        "SELECT tender_id FROM hidden_tenders WHERE tender_id NOT IN (SELECT tender_id FROM bids)"
    )
    return {row[0] for row in rows}


def hide(db, tender_id):
    """Hide a tender. Returns False for an unknown one."""
    create_hidden(db)
    if not db.execute("SELECT 1 FROM tenders WHERE tender_id=?", (tender_id,)).fetchone():
        return False
    db.execute("INSERT OR IGNORE INTO hidden_tenders VALUES (?, ?)", (tender_id, rome_now()))
    return True


def show(db, tender_id):
    create_hidden(db)
    db.execute("DELETE FROM hidden_tenders WHERE tender_id=?", (tender_id,))
