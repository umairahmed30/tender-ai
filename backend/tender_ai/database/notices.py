"""Read the official notice data that ted/ and anac/ store for each tender."""

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from html import unescape
from pathlib import Path
from zoneinfo import ZoneInfo

from tender_ai.core.config import ANAC_SITE
from tender_ai.database.connection import database
from tender_ai.database.kept import kept

# Summary of the notice, written for tenders whose buyer files could not be collected.
TED_FILE, ANAC_FILE = "ted-notice.txt", "anac-notice.txt"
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


def deadline_moved(before, after):
    """True for another deadline, not for the same day with a time added."""
    if not before or not after:
        return False
    length = min(len(before), len(after))
    return before[:length] != after[:length]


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
    return f"Official history of the deadline: {path} (latest notice {steps[-1]['notice']})."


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


def save_codes(db, tender_id, cigs):
    db.executemany("INSERT OR IGNORE INTO tender_codes VALUES (?, ?)", [(tender_id, cig) for cig in cigs])


def saved_codes(db, tender_id):
    """Return the CIG of each lot. The CIG is the code that names an Italian tender on every website."""
    try:
        rows = db.execute("SELECT cig FROM tender_codes WHERE tender_id=? ORDER BY rowid", (tender_id,))
    except sqlite3.OperationalError:
        return []
    return [row[0] for row in rows]


def official_notice(tender_id):
    """Return the stored official data of a tender with its CIG codes, or {} before the first update."""
    try:
        with database(read_only=True) as db:
            row = db.execute("SELECT notice FROM notice_details WHERE tender_id=?", (tender_id,)).fetchone()
            codes = saved_codes(db, tender_id)
    except sqlite3.OperationalError:
        return {}
    return json.loads(row[0]) | {"cig": codes} if row else {}


@kept
def latest_deadlines(db):
    """Map each tender to the deadline dates in its newest official version."""
    try:
        rows = db.execute("SELECT tender_id, notice FROM notice_details").fetchall()
    except sqlite3.OperationalError:
        return {}
    return {tid: sorted({d[:10] for d in deadlines(json.loads(notice))}) for tid, notice in rows}


def is_summary(path):
    """True for our own summary of the notice, which is no buyer document."""
    return Path(path).name in (TED_FILE, ANAC_FILE)


def buyer_files(paths):
    return [path for path in paths if not is_summary(path)]


def add_files(db, tender_id, paths, *, status=None, keep_summary=False):
    """Add files to a tender without losing any that were added meanwhile.

    Uploads and the daily refresh can run together, so the list is read again
    under a write lock instead of trusting a copy read earlier. Buyer files
    replace our own summary of the notice.
    """
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()
    if not row:
        raise ValueError(f"Unknown tender ID {tender_id}")
    saved = json.loads(row[0] or "[]")
    kept = buyer_files(saved) if paths and not keep_summary else saved
    kept = list(dict.fromkeys([*kept, *paths]))
    db.execute(
        "UPDATE tenders SET local_paths=?, download_status=COALESCE(?, download_status) WHERE tender_id=?",
        (json.dumps(kept), status, tender_id),
    )
    return kept


@lru_cache(maxsize=4096)
def added_at(raw_path):
    """When a tender was saved here, in Italian time, from its response folder name."""
    match = re.search(r"(\d{8}T\d{6})\d*Z", raw_path or "")
    if not match:
        return None
    moment = datetime.strptime(match[1], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
    return moment.astimezone(ROME).strftime("%Y-%m-%d %H:%M")


def durations(notice):
    """Return each distinct contract duration in Italian units, for example 24 mesi."""
    amounts = values(notice.get("duration-period-value-lot"))
    units = values(notice.get("duration-period-unit-lot"))
    if len(amounts) != len(units):
        return []
    pairs = zip(amounts, units, strict=True)
    return list(dict.fromkeys(f"{n} {UNITS.get(unit, unit.lower())}" for n, unit in pairs))


def notice_lots(notice):
    """List the lots of an official notice, when it has several.

    ANAC gives each lot with its own values. TED gives one list of titles, one of values and one of
    deadlines, so these are only joined when each list has one entry for every lot.
    """
    if notice.get("lots"):
        return notice["lots"] if len(notice["lots"]) > 1 else []
    titles = [unescape(title) for title in values(notice.get("title-lot"))]
    if len(titles) < 2:
        return []
    amounts = values(notice.get("estimated-value-lot"))
    days = values(notice.get("deadline-receipt-tender-date-lot"))
    times = values(notice.get("deadline-receipt-tender-time-lot"))
    good = len(titles) == len(days) == len(times)
    return [
        dict(
            title=title,
            cig="",
            value=str(amounts[index]) if len(amounts) == len(titles) else None,
            deadline=f"{days[index][:10]} {times[index][:5]}" if good else None,
        )
        for index, title in enumerate(titles)
    ]


@kept
def repeated(db):
    """Return tenders that repeat one saved earlier under another number.

    That is a later version of a TED notice, or the TED notice of a tender that ANAC had
    first. The first saved ID stays visible and already carries the newest official data.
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
        # ANAC adds the number of the TED notice once there is one.
        numbers = (tender_id, notice.get("publication-number"), notice.get("ted-notice"))
        keys |= {("number", number) for number in numbers if number}
        if keys & seen:
            extra.add(tender_id)
        seen |= keys
    return extra


def notice_page(tender_id, notice):
    """Return the address of the official notice."""
    if notice.get("source") == "anac":
        return f"{ANAC_SITE}/bandi/{notice['notice-identifier']}"
    return f"https://ted.europa.eu/it/notice/-/detail/{tender_id}"


@kept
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
            lots=notice_lots(notice),
            description=unescape(" ".join(values(notice.get("description-proc")))) or None,
            requirements=list(
                dict.fromkeys(map(unescape, values(notice.get("selection-criterion-description-lot"))))
            ),
            guarantee=list(
                dict.fromkeys(map(unescape, values(notice.get("guarantee-required-description-lot"))))
            ),
            notice_url=notice_page(tender_id, notice),
            buyer_pages=[link for link in dict.fromkeys(links) if link.startswith(("https://", "http://"))],
        )
    return result
