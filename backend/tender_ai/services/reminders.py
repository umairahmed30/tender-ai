"""Reminders 7, 3 and 1 days before the deadline of a bid that is still to be sent."""

from datetime import date

from tender_ai.database.notices import details, is_open, latest_deadlines, rome_now
from tender_ai.services.bids import create_bids, deadline_of

STAGES = (1, 3, 7)
TO_SEND = ("interested", "preparing")


def create_reminders(db):
    db.execute("""CREATE TABLE IF NOT EXISTS seen_reminders (
        tender_id TEXT, deadline TEXT, stage INTEGER, PRIMARY KEY (tender_id, deadline, stage))""")


def reminders(db):
    """List the reminders that nobody has put away, the closest deadline first.

    Each stage comes once. A deadline that moves starts them again.
    """
    create_bids(db)
    create_reminders(db)
    marks = ",".join("?" * len(TO_SEND))
    rows = db.execute(f"SELECT tender_id FROM bids WHERE status IN ({marks})", TO_SEND).fetchall()
    if not rows:
        return []
    official, latest = details(db), latest_deadlines(db)
    seen = set(db.execute("SELECT tender_id, deadline, stage FROM seen_reminders"))
    today, found = date.fromisoformat(rome_now()[:10]), []
    for (tender_id,) in rows:
        deadline = deadline_of(official, latest, tender_id)
        if not deadline or not is_open(deadline):
            continue
        days = (date.fromisoformat(deadline[:10]) - today).days
        stage = next((stage for stage in STAGES if days <= stage), None)
        if stage and (tender_id, deadline, stage) not in seen:
            found.append(dict(tender_id=tender_id, deadline=deadline, days=days, stage=stage))
    return sorted(found, key=lambda item: item["deadline"])


def put_away(db, tender_id):
    """Put the current reminder of a bid away. The next stage still comes."""
    current = next((item for item in reminders(db) if item["tender_id"] == tender_id), None)
    if current:
        db.execute(
            "INSERT OR IGNORE INTO seen_reminders VALUES (?, ?, ?)",
            (tender_id, current["deadline"], current["stage"]),
        )
    return bool(current)
