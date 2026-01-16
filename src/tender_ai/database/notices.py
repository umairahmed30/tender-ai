"""Read the official TED data stored for each tender by ingestion/notice_details.py."""

import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# Summary written for tenders whose buyer files could not be collected.
NOTICE_FILE = "ted-notice.txt"
ROME = ZoneInfo("Europe/Rome")
UNITS = {"DAY": "giorni", "WEEK": "settimane", "MONTH": "mesi", "YEAR": "anni"}


def values(field):
    """Return the texts in a TED field, preferring Italian, then English."""
    if field is None:
        return []
    if isinstance(field, dict):
        return values(field.get("ita") or field.get("eng") or next(iter(field.values()), None))
    if isinstance(field, list):
        return [text for item in field for text in values(item)]
    text = " ".join(str(field).split())
    return [text] if text else []


def deadlines(notice):
    """Return each distinct offer deadline in Italian time, earliest first."""
    days = values(notice.get("deadline-receipt-tender-date-lot"))
    times = values(notice.get("deadline-receipt-tender-time-lot"))
    found = set()
    for index, day in enumerate(days):
        if len(times) != len(days):
            found.add(day[:10])
            continue
        try:
            moment = datetime.fromisoformat(f"{day[:10]}T{times[index]}")
        except ValueError:
            found.add(day[:10])
            continue
        # Some buyers enter the summer offset in winter. TED shows the clock time
        # as entered, so only times from clearly different zones are converted.
        if moment.tzinfo and moment.utcoffset() not in (timedelta(hours=1), timedelta(hours=2)):
            moment = moment.astimezone(ROME)
        found.add(moment.strftime("%Y-%m-%d %H:%M"))
    return sorted(found)


def rome_now():
    """Current Italian date and time, in the format used for deadlines."""
    return datetime.now(ROME).strftime("%Y-%m-%d %H:%M")


def is_open(deadline):
    """Tell whether a deadline, with or without a time, is still ahead in Italy."""
    return deadline >= rome_now()[: len(deadline)]


def title_key(notice):
    """Reduce a title to its letters and digits, to compare versions of a notice."""
    return re.sub(r"[\W_]", "", " ".join(values(notice.get("notice-title"))).casefold())


def same_tender(own, notices):
    """Keep the versions of one tender.

    Some buyers use one procedure ID for all of their tenders, so a version must
    also have the same title or be linked to this tender as an official change.
    """

    def names(notice):
        found = values(notice.get("notice-identifier")) + [str(notice.get("publication-number"))]
        return {name[:36] for name in found}

    def refers(notice):
        return {name[:36] for name in values(notice.get("change-notice-version-identifier"))}

    group, rest = [own], [n for n in notices if n.get("publication-number") != own.get("publication-number")]
    known, links, title = names(own), refers(own), title_key(own)
    while True:
        more = [n for n in rest if (title and title_key(n) == title) or names(n) & links or refers(n) & known]
        if not more:
            return group
        for notice in more:
            group.append(notice)
            rest.remove(notice)
            known |= names(notice)
            links |= refers(notice)


def describe_history(steps):
    """Summarize an official deadline change in one sentence."""
    if len(steps) < 2:
        return ""
    path = " → ".join(step["deadline"] for step in steps)
    return f"Official TED history of the deadline: {path} (latest notice {steps[-1]['notice']})."


def create_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS notice_details (
        tender_id TEXT PRIMARY KEY, procedure_id TEXT, notice TEXT NOT NULL,
        history TEXT NOT NULL, updated_at TEXT NOT NULL)""")


def saved_history(db, tender_id):
    """Return the stored deadline history, or an empty list before the first update."""
    try:
        row = db.execute("SELECT history FROM notice_details WHERE tender_id=?", (tender_id,)).fetchone()
    except sqlite3.OperationalError:
        return []
    return json.loads(row[0]) if row else []


def latest_deadlines(db):
    """Map each tender to the deadline dates in its newest official version."""
    try:
        rows = db.execute("SELECT tender_id, notice FROM notice_details").fetchall()
    except sqlite3.OperationalError:
        return {}
    return {tid: sorted({d[:10] for d in deadlines(json.loads(notice))}) for tid, notice in rows}


def buyer_files(paths):
    return [path for path in paths if Path(path).name != NOTICE_FILE]


def durations(notice):
    """Return each distinct contract duration in Italian units, for example 24 mesi."""
    amounts = values(notice.get("duration-period-value-lot"))
    units = values(notice.get("duration-period-unit-lot"))
    if len(amounts) != len(units):
        return []
    pairs = zip(amounts, units, strict=True)
    return list(dict.fromkeys(f"{n} {UNITS.get(unit, unit.lower())}" for n, unit in pairs))


def repeated(db):
    """Return tenders that repeat a procedure saved earlier under another notice number.

    The first saved ID stays visible and already carries the newest official data.
    """
    try:
        rows = db.execute("""
            SELECT d.tender_id, d.procedure_id, d.notice FROM notice_details d
            JOIN tenders t ON t.tender_id = d.tender_id
            WHERE d.procedure_id IS NOT NULL ORDER BY t.rowid
        """).fetchall()
    except sqlite3.OperationalError:
        return set()
    seen, extra = set(), set()
    for tender_id, procedure, raw in rows:
        notice = json.loads(raw)
        # Versions share the title, or already resolve to the same newest notice.
        keys = {(procedure, title_key(notice)), (procedure, notice.get("publication-number"))}
        if keys & seen:
            extra.add(tender_id)
        seen |= keys
    return extra


def details(db):
    """Map each tender to the official facts shown in lists and on its page."""
    try:
        rows = db.execute("SELECT tender_id, notice, history FROM notice_details").fetchall()
    except sqlite3.OperationalError:
        return {}
    result = {}
    for tender_id, raw, steps in rows:
        notice, history = json.loads(raw), json.loads(steps)
        amount = "".join(values(notice.get("estimated-value-proc"))[:1])
        currency = "".join(values(notice.get("estimated-value-cur-proc"))[:1]) or "EUR"
        try:
            value = float(amount)
        except ValueError:
            value = None
        links = values(notice.get("document-url-lot")) + values(notice.get("submission-url-lot"))
        result[tender_id] = dict(
            deadline_at=history[-1]["deadline"] if history else None,
            history=history,
            estimated_value=value,
            currency=currency,
            durations=durations(notice),
            description=" ".join(values(notice.get("description-proc"))) or None,
            requirements=list(dict.fromkeys(values(notice.get("selection-criterion-description-lot")))),
            guarantee=list(dict.fromkeys(values(notice.get("guarantee-required-description-lot")))),
            buyer_pages=[link for link in dict.fromkeys(links) if link.startswith(("https://", "http://"))],
        )
    return result
