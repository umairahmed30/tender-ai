"""Write down who did what on a tender. Entries can be added, never changed or deleted."""

from tender_ai.database.notices import rome_now

MAX_NAME = 60


def create_activity(db):
    """Create the table. Two triggers make the database itself refuse to change or delete an entry."""
    db.execute("""CREATE TABLE IF NOT EXISTS activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT, tender_id TEXT NOT NULL, at TEXT NOT NULL,
        person TEXT NOT NULL DEFAULT '', action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '')""")
    db.execute("CREATE INDEX IF NOT EXISTS activity_tender ON activity (tender_id, id)")
    for change in ("UPDATE", "DELETE"):
        db.execute(
            f"CREATE TRIGGER IF NOT EXISTS activity_no_{change.lower()} BEFORE {change} ON activity "
            "BEGIN SELECT RAISE(ABORT, 'The history cannot be changed.'); END"
        )


def record(db, tender_id, person, action, detail=""):
    """Add one entry. The caller's transaction saves it together with the change itself."""
    create_activity(db)
    db.execute(
        "INSERT INTO activity (tender_id, at, person, action, detail) VALUES (?, ?, ?, ?, ?)",
        (tender_id, rome_now(), " ".join(person.split())[:MAX_NAME], action, detail[:500]),
    )


def history(db, tender_id):
    """Return the entries of one tender, newest first."""
    create_activity(db)
    rows = db.execute(
        "SELECT at, person, action, detail FROM activity WHERE tender_id=? ORDER BY id DESC", (tender_id,)
    ).fetchall()
    return [dict(at=at, person=person, action=action, detail=detail) for at, person, action, detail in rows]
