"""Saved companies, and what each update changed for them.

For every company we remember which tenders fitted it and their deadline. After an
update the new result is compared with that, so only real changes are reported:
a new tender that fits, a moved deadline, or new documents.
"""

import json

from tender_ai.database.notices import deadline_moved, details, is_open, rome_now
from tender_ai.matching.engine import evaluate_database
from tender_ai.matching.services import validate_profile
from tender_ai.services.hidden import hidden

FITTING = ("shortlist", "review")
KINDS = ("new", "deadline", "documents")
MAX_COMPANIES = 50
MAX_PROFILE = 100_000


def create_tables(db):
    """Create the tables for companies, the tenders that fitted them last time, and their news."""
    # AUTOINCREMENT: a browser may remember the number of a deleted company.
    db.execute("""CREATE TABLE IF NOT EXISTS companies (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, profile TEXT NOT NULL,
        updated_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS company_matches (
        company_id INTEGER, tender_id TEXT, deadline TEXT, decision TEXT, fits INTEGER NOT NULL,
        PRIMARY KEY (company_id, tender_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS alerts (
        company_id INTEGER, tender_id TEXT, kind TEXT, before TEXT, after TEXT,
        found_at TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (company_id, tender_id, kind, found_at))""")


def companies(db):
    """List the saved companies with the number of tenders that have unread changes."""
    create_tables(db)
    rows = db.execute("SELECT id, name, profile FROM companies ORDER BY name COLLATE NOCASE, id").fetchall()
    return [
        dict(
            id=number,
            name=name,
            profile=json.loads(profile),
            unread=sum(not item["seen"] for item in alerts(db, number)),
        )
        for number, name, profile in rows
    ]


def save_company(db, profile, number=None):
    """Add or change a company and return its number. Tenders that already fit are not news."""
    create_tables(db)
    validate_profile(profile)
    name = " ".join(profile["name"].split())[:120] or "My company"
    profile = {**profile, "name": name}
    text = json.dumps(profile, ensure_ascii=False)
    if len(text) > MAX_PROFILE:
        raise ValueError("This company profile is too long.")
    if number is None:
        if db.execute("SELECT COUNT(*) FROM companies").fetchone()[0] >= MAX_COMPANIES:
            raise ValueError(f"You can save up to {MAX_COMPANIES} companies.")
        number = db.execute(
            "INSERT INTO companies (name, profile, updated_at) VALUES (?, ?, ?)", (name, text, rome_now())
        ).lastrowid
    else:
        changed = db.execute(
            "UPDATE companies SET name=?, profile=?, updated_at=? WHERE id=?",
            (name, text, rome_now(), number),
        )
        if not changed.rowcount:
            raise LookupError("This company is no longer saved.")
    _compare(db, number, profile)
    return number


def delete_company(db, number):
    """Delete a company with its news. Returns False when it is already gone."""
    create_tables(db)
    found = db.execute("DELETE FROM companies WHERE id=?", (number,)).rowcount
    db.execute("DELETE FROM company_matches WHERE company_id=?", (number,))
    db.execute("DELETE FROM alerts WHERE company_id=?", (number,))
    return bool(found)


def _compare(db, number, profile):
    """Match one company again. Store the result and return what changed since the last time."""
    results = evaluate_database(db, profile, read_rejected=False)
    official = details(db)
    fitting = {item["tender_id"]: item for item in results if item["decision"] in FITTING}
    now = {
        tid: (official.get(tid) or {}).get("deadline_at") or item["deadline"] for tid, item in fitting.items()
    }
    before = dict(
        db.execute("SELECT tender_id, deadline FROM company_matches WHERE company_id=?", (number,)).fetchall()
    )
    changes = []
    for tender_id, deadline in now.items():
        if tender_id not in before:
            changes.append((tender_id, "new", None, None))
        elif deadline_moved(before[tender_id], deadline):
            changes.append((tender_id, "deadline", before[tender_id], deadline))
    # Tenders that stopped fitting stay remembered, so they are not "new" when they return.
    db.execute("UPDATE company_matches SET fits=0 WHERE company_id=?", (number,))
    db.executemany(
        "INSERT OR REPLACE INTO company_matches VALUES (?, ?, ?, ?, 1)",
        [
            (number, tid, deadline or before.get(tid), fitting[tid]["decision"])
            for tid, deadline in now.items()
        ],
    )
    return changes, now, before


def check_companies(db, documents=()):
    """Compare every company after an update and save the changes as alerts.

    ``documents`` holds the tenders that got new or changed files. Returns a list of
    (company name, {kind: count}).
    """
    create_tables(db)
    found_at, report = rome_now(), []
    for number, name, text in db.execute("SELECT id, name, profile FROM companies").fetchall():
        changes, now, before = _compare(db, number, json.loads(text))
        changes += [(tid, "documents", None, None) for tid in documents if tid in now and tid in before]
        db.executemany(
            "INSERT OR IGNORE INTO alerts (company_id, tender_id, kind, before, after, found_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(number, *change, found_at) for change in changes],
        )
        db.commit()  # One company at a time, so nobody waits long for the database.
        report.append((name, {kind: sum(change[1] == kind for change in changes) for kind in KINDS}))
    return report


def alerts(db, number, since=None):
    """List the tenders with unread changes, and with ``since`` also the ones read since that day.

    Closed tenders and ones that no longer fit are left out. Good fits come before
    ones that need a check.
    """
    create_tables(db)
    rows = db.execute(
        """SELECT a.tender_id, a.kind, a.before, a.after, a.found_at, a.seen, m.deadline, m.decision FROM alerts a
        JOIN company_matches m ON m.company_id = a.company_id AND m.tender_id = a.tender_id AND m.fits = 1
        JOIN tenders t ON t.tender_id = a.tender_id
        WHERE a.company_id = ? AND (a.seen = 0 OR a.found_at >= ?)
        ORDER BY a.found_at DESC, a.kind DESC""",
        (number, since or "9999"),
    )
    found, put_away = {}, hidden(db)
    for tender_id, kind, before, after, found_at, seen, deadline, decision in rows:
        if tender_id in put_away or (deadline and not is_open(deadline)):
            continue
        item = found.setdefault(
            tender_id, dict(tender_id=tender_id, seen=True, deadline=deadline, decision=decision, changes=[])
        )
        item["seen"] &= bool(seen)
        item["changes"].append(dict(kind=kind, before=before, after=after, found_at=found_at))
    return sorted(
        found.values(),
        key=lambda item: (item["seen"], item["decision"] != FITTING[0], item["deadline"] or "9999"),
    )


def mark_seen(db, number, until):
    """Mark the alerts found up to a moment as read, so newer ones are not missed."""
    create_tables(db)
    db.execute("UPDATE alerts SET seen=1 WHERE company_id=? AND found_at<=?", (number, until))


def summary(counts):
    """Say in one line what changed for a company."""
    parts = []
    if counts["new"]:
        parts.append(f"{counts['new']} new tender{'s' if counts['new'] > 1 else ''}")
    if counts["deadline"]:
        parts.append(f"{counts['deadline']} deadline{'s' if counts['deadline'] > 1 else ''} moved")
    if counts["documents"]:
        parts.append(f"{counts['documents']} got new documents")
    return ", ".join(parts) or "nothing new"
