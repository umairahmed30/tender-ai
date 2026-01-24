"""Follow the tenders a person decided to work on.

Each tracked tender has a status and notes. The deadline the person last saw is kept
too, so a moved deadline stays visible until they confirm it.
"""

from tender_ai.database.notices import deadline_moved, details, latest_deadlines, rome_now

OPEN = ("interested", "preparing", "submitted")
STATUSES = (*OPEN, "won", "lost")
MAX_NOTES = 10_000


def create_bids(db):
    db.execute("""CREATE TABLE IF NOT EXISTS bids (
        tender_id TEXT PRIMARY KEY, status TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
        started_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        deadline TEXT, new_documents INTEGER NOT NULL DEFAULT 0)""")


def deadline_of(official, latest, tender_id):
    facts = official.get(tender_id) or {}
    return facts.get("deadline_at") or (latest.get(tender_id) or [None])[-1]


def tracked(db):
    """Return the tracked tenders with their status, notes and unconfirmed changes."""
    create_bids(db)
    rows = db.execute(
        "SELECT b.tender_id, b.status, b.notes, b.started_at, b.updated_at, b.deadline, b.new_documents "
        "FROM bids b JOIN tenders t ON t.tender_id = b.tender_id"
    ).fetchall()
    if not rows:
        return {}
    official, latest = details(db), latest_deadlines(db)
    found = {}
    for tid, status, notes, started_at, updated_at, seen, new_documents in rows:
        # Changes only matter while the bid is still running.
        running = status in OPEN
        moved = running and deadline_moved(seen, deadline_of(official, latest, tid))
        found[tid] = dict(
            status=status,
            notes=notes,
            started_at=started_at,
            updated_at=updated_at,
            moved_from=seen if moved else None,
            new_documents=bool(running and new_documents),
        )
    return found


def statuses(db):
    """Map each tracked tender to its status."""
    create_bids(db)
    return dict(db.execute("SELECT tender_id, status FROM bids").fetchall())


def unread(db):
    """Count the bids with a change that was not confirmed yet."""
    return sum(bool(bid["moved_from"] or bid["new_documents"]) for bid in tracked(db).values())


def save_bid(db, tender_id, status=None, notes=None):
    """Start following a tender, or change its status or notes."""
    create_bids(db)
    if status is not None and status not in STATUSES:
        raise ValueError("Unknown status.")
    if notes is not None and len(notes) > MAX_NOTES:
        raise ValueError(f"Notes can have up to {MAX_NOTES:,} characters.")
    if not db.execute("SELECT 1 FROM tenders WHERE tender_id=?", (tender_id,)).fetchone():
        raise LookupError("Unknown tender ID.")
    now = rome_now()
    added = db.execute(
        "INSERT OR IGNORE INTO bids (tender_id, status, notes, started_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (tender_id, status or OPEN[0], notes or "", now, now),
    )
    if added.rowcount:
        confirm(db, tender_id)
        return
    db.execute(
        "UPDATE bids SET status=COALESCE(?, status), notes=COALESCE(?, notes), updated_at=? WHERE tender_id=?",
        (status, notes, now, tender_id),
    )


def confirm(db, tender_id):
    """Remember that the person has seen the current deadline and documents."""
    create_bids(db)
    current = deadline_of(details(db), latest_deadlines(db), tender_id)
    changed = db.execute(
        "UPDATE bids SET deadline=COALESCE(?, deadline), new_documents=0 WHERE tender_id=?",
        (current, tender_id),
    )
    return bool(changed.rowcount)


def remove_bid(db, tender_id):
    create_bids(db)
    return bool(db.execute("DELETE FROM bids WHERE tender_id=?", (tender_id,)).rowcount)


def running(db):
    """Return the tenders whose bid is not finished. Every update checks their buyers."""
    return {tid for tid, status in statuses(db).items() if status in OPEN}


def note_documents(db, documents):
    """Mark the running bids that got new or changed files. Returns their tender IDs."""
    changed = sorted(running(db) & set(documents))
    # A bid that started before the deadline was known gets its first one here.
    waiting = db.execute("SELECT tender_id FROM bids WHERE deadline IS NULL").fetchall()
    if waiting:
        official, latest = details(db), latest_deadlines(db)
        db.executemany(
            "UPDATE bids SET deadline=? WHERE tender_id=?",
            [(deadline_of(official, latest, tid), tid) for (tid,) in waiting],
        )
    db.executemany("UPDATE bids SET new_documents=1 WHERE tender_id=?", [(tid,) for tid in changed])
    return changed
