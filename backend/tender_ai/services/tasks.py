"""The checklist of a bid: what to prepare, who does it and by when.

Suggestions come from the requirements found in the documents, and from the steps that most
Italian tenders share. A person decides which ones to add.
"""

import re

from tender_ai.database.notices import rome_now
from tender_ai.services import bids

MAX_TASKS, MAX_TITLE, MAX_PERSON, MAX_NOTES = 100, 300, 60, 2000
# "done" is not stored: a task is done when it has a day on which it was done.
OPEN = ("todo", "doing", "waiting")

# How to say each kind of requirement as something to do.
TO_DO = {
    "turnover": "Prove the turnover",
    "similar_work": "Collect proof of similar contracts",
    "registration": "Check the registration: {title}",
    "certificate": "Get the certificate {title}",
    "insurance": "Get the insurance: {title}",
    "soa": "Check the qualification {title}",
}
GUARANTEE = ("step:guarantee", "Get the bid guarantee (garanzia provvisoria)")
STEPS = (
    ("step:portal", "Register on the website where the offer is sent"),
    ("step:visit", "Check if a site visit is needed, and book it"),
    ("step:questions", "Send questions to the buyer before their last day"),
    ("step:dgue", "Fill in the self-declaration (DGUE)"),
    ("step:fee", "Check if the ANAC fee is due, and pay it"),
    ("step:technical", "Write the technical offer"),
    ("step:price", "Prepare the price offer"),
    ("step:sign", "Sign the files with a digital signature"),
    ("step:send", "Send the offer before the deadline"),
)


def create_tasks(db):
    """Create the table, and add the columns that checklists from before do not have."""
    db.execute("""CREATE TABLE IF NOT EXISTS bid_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, tender_id TEXT NOT NULL, key TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', person TEXT NOT NULL DEFAULT '',
        due TEXT, done_at TEXT, done_by TEXT NOT NULL DEFAULT '')""")
    have = {row[1] for row in db.execute("PRAGMA table_info(bid_tasks)")}
    # Checklists made before December 2026 have neither.
    for name, default in (("status", OPEN[0]), ("notes", "")):
        if name not in have:
            db.execute(f"ALTER TABLE bid_tasks ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
    db.execute("CREATE INDEX IF NOT EXISTS bid_tasks_tender ON bid_tasks (tender_id)")


NAMES = ("id", "key", "title", "detail", "person", "due", "done_at", "done_by", "status", "notes")


def _task(row):
    task = dict(zip(NAMES, row, strict=False))
    return {**task, "status": "done" if task["done_at"] else task["status"]}


def tasks(db, tender_id):
    """List the tasks of one bid, closest date first. Finished ones keep their place."""
    create_tasks(db)
    rows = db.execute(
        f"SELECT {', '.join(NAMES)} FROM bid_tasks WHERE tender_id=? ORDER BY due IS NULL, due, id",
        (tender_id,),
    )
    return [_task(row) for row in rows]


def open_tasks(db):
    """List the open tasks of running bids, closest date first, each with its tender."""
    create_tasks(db)
    bids.create_bids(db)
    rows = db.execute(
        f"SELECT {', '.join('t.' + name for name in NAMES)}, t.tender_id FROM bid_tasks t "
        "JOIN bids b ON b.tender_id = t.tender_id "
        f"WHERE t.done_at IS NULL AND b.status IN ({','.join('?' * len(bids.OPEN))}) "
        "ORDER BY t.due IS NULL, t.due, t.id",
        bids.OPEN,
    )
    return [{**_task(row), "tender_id": row[-1]} for row in rows]


def summaries(db):
    """Map each bid that has tasks to how many there are, how many are done and the next date."""
    create_tasks(db)
    rows = db.execute(
        "SELECT tender_id, COUNT(*), COUNT(done_at), MIN(CASE WHEN done_at IS NULL THEN due END) "
        "FROM bid_tasks GROUP BY tender_id"
    )
    return {tid: dict(total=total, done=done, next_due=due) for tid, total, done, due in rows}


def due_soon(db, until):
    """Count the open tasks of running bids with a date up to this day, late ones too."""
    create_tasks(db)
    bids.create_bids(db)
    marks = ",".join("?" * len(bids.OPEN))
    return db.execute(
        "SELECT COUNT(*) FROM bid_tasks t JOIN bids b ON b.tender_id = t.tender_id "
        f"WHERE t.done_at IS NULL AND t.due <= ? AND b.status IN ({marks})",
        (until, *bids.OPEN),
    ).fetchone()[0]


def suggestions(rules, guarantee, existing):
    """List what could be added. Things that are already on the checklist are left out."""
    found = []
    for rule in rules:
        if rule["kind"] in TO_DO and not rule["title"].startswith("No "):
            title = TO_DO[rule["kind"]].format(title=rule["title"])
            found.append(dict(key=rule["key"], title=title, detail=rule["detail"]))
    if guarantee:
        found.append(dict(key=GUARANTEE[0], title=GUARANTEE[1], detail=" ".join(guarantee)[:300]))
    found += [dict(key=key, title=title, detail="") for key, title in STEPS]
    have = {task["key"] for task in existing if task["key"]}
    texts, left = set(), []
    for item in found:
        # The same rule can stand in two documents.
        text = (item["title"], item["detail"])
        if item["key"] not in have and text not in texts:
            texts.add(text)
            left.append(item)
    return left


def _clean(title=None, person=None, due=None, notes=None):
    """Tidy what a person typed. Raises ValueError with a message for that person."""
    if title is not None:
        title = " ".join(title.split())
        if not title or len(title) > MAX_TITLE:
            raise ValueError(f"Describe the task in 1 to {MAX_TITLE} characters.")
    if person is not None:
        person = " ".join(person.split())[:MAX_PERSON]
    if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        raise ValueError("Give the date as year-month-day.")
    if notes and len(notes) > MAX_NOTES:
        raise ValueError(f"A note can have up to {MAX_NOTES:,} characters.")
    return title, person, due


def add(db, tender_id, items):
    """Add tasks to a tender that is being followed."""
    create_tasks(db)
    if tender_id not in bids.statuses(db):
        raise LookupError("Follow this tender first.")
    count = db.execute("SELECT COUNT(*) FROM bid_tasks WHERE tender_id=?", (tender_id,)).fetchone()[0]
    if count + len(items) > MAX_TASKS:
        raise ValueError(f"A checklist can have up to {MAX_TASKS} tasks.")
    for item in items:
        title, person, due = _clean(item["title"], item.get("person", ""), item.get("due"))
        db.execute(
            "INSERT INTO bid_tasks (tender_id, key, title, detail, person, due) VALUES (?, ?, ?, ?, ?, ?)",
            (tender_id, item.get("key", ""), title, item.get("detail", ""), person, due or None),
        )


def change(db, tender_id, number, changes, by=""):
    """Change only the given fields of a task. Returns the task as it was."""
    old = next((task for task in tasks(db, tender_id) if task["id"] == number), None)
    if not old:
        raise LookupError("This task is no longer on the checklist.")
    title, person, due = _clean(*(changes.get(name) for name in ("title", "person", "due", "notes")))
    values = {}
    if title is not None:
        values["title"] = title
    if person is not None:
        values["person"] = person
    if "due" in changes:
        values["due"] = due or None
    if changes.get("notes") is not None:
        values["notes"] = changes["notes"].strip()
    done, status = changes.get("done"), changes.get("status")
    if status:
        if status not in (*OPEN, "done"):
            raise ValueError("Unknown status.")
        done = status == "done"
        if not done:
            values["status"] = status
    if done is not None and done != bool(old["done_at"]):
        values["done_at"] = rome_now() if done else None
        values["done_by"] = by if done else ""
        # A task that is opened again starts from the beginning.
        values.setdefault("status", OPEN[0])
    if values:
        fields = ", ".join(f"{name}=?" for name in values)
        db.execute(f"UPDATE bid_tasks SET {fields} WHERE id=?", (*values.values(), number))
    return old


def remove(db, tender_id, number):
    """Delete one task and return it, or None when it is already gone."""
    old = next((task for task in tasks(db, tender_id) if task["id"] == number), None)
    db.execute("DELETE FROM bid_tasks WHERE tender_id=? AND id=?", (tender_id, number))
    return old


def remove_all(db, tender_id):
    create_tasks(db)
    db.execute("DELETE FROM bid_tasks WHERE tender_id=?", (tender_id,))
