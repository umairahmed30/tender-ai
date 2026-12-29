"""Remember what a person decided about each rule and fact found in the documents.

A decision belongs to the exact words of the document. When the buyer publishes a new
file with other words, the rule needs a new check and the old one is shown as outdated.
"""

import hashlib
import re

from tender_ai.database.notices import rome_now
from tender_ai.services.activity import record

# verified: the document really says this. wrong: we read it wrongly.
# settled: the document and the notice disagreed, and the buyer said which one is right.
RESULTS = {
    "verified": "Verified",
    "wrong": "Marked as wrong",
    "settled": "Recorded the buyer's answer",
}
MAX_NOTE = 2000


def item_key(kind, detail, excerpt):
    """Identify a finding by what it says and by its words, not by file name or page."""
    words = re.sub(r"\W+", " ", excerpt).strip().lower()
    return hashlib.sha256(f"{kind}\0{detail}\0{words}".encode()).hexdigest()[:20]


def create_checks(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rule_checks (
        tender_id TEXT NOT NULL, key TEXT NOT NULL, result TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
        person TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL,
        source TEXT NOT NULL, page INTEGER NOT NULL, PRIMARY KEY (tender_id, key))""")


def checks(db, tender_id):
    """Return {key: decision} for one tender."""
    create_checks(db)
    names = ("result", "note", "person", "at", "title", "detail", "source", "page")
    rows = db.execute(f"SELECT key, {', '.join(names)} FROM rule_checks WHERE tender_id=?", (tender_id,))
    return {key: dict(zip(names, rest, strict=True)) for key, *rest in rows.fetchall()}


def save_check(db, tender_id, key, item, result, note="", person=""):
    """Save a decision about a finding, given as title, detail, source and page."""
    if result not in RESULTS:
        raise ValueError("Unknown result.")
    note = note.strip()
    if len(note) > MAX_NOTE:
        raise ValueError(f"A note can have up to {MAX_NOTE:,} characters.")
    if result == "wrong" and not note:
        raise ValueError("Write what is wrong, so that others can use it.")
    if result == "settled" and not note:
        raise ValueError("Write what the buyer answered.")
    old = checks(db, tender_id).get(key)
    if old and (old["result"], old["note"]) == (result, note):
        return
    db.execute(
        "INSERT OR REPLACE INTO rule_checks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            tender_id,
            key,
            result,
            note,
            " ".join(person.split())[:60],
            rome_now(),
            item["title"],
            item["detail"],
            item["source"],
            item["page"],
        ),
    )
    detail = f"{item['title']}: {item['detail']}" + (f" ({note})" if note else "")
    record(db, tender_id, person, RESULTS[result], detail)


def remove_check(db, tender_id, key, person=""):
    """Take a decision back. The history keeps it."""
    old = checks(db, tender_id).get(key)
    if not old:
        return False
    db.execute("DELETE FROM rule_checks WHERE tender_id=? AND key=?", (tender_id, key))
    record(db, tender_id, person, "Took a check back", f"{old['title']}: {old['detail']}")
    return True
