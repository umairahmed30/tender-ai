"""Find the deadline, the value and the CPV code in the documents, and compare them with the notice.

The official notice and the buyer's documents do not always agree. A bidder has to know
that before the earlier of two deadlines has passed.
"""

import hashlib
import json
import re
import sqlite3
from decimal import Decimal
from pathlib import Path

from tender_ai.database.notices import buyer_files
from tender_ai.documents.document_text import Page
from tender_ai.extraction import deadlines, tables
from tender_ai.extraction import extract as extractor
from tender_ai.extraction.requirements import pages_key

FIELDS = ("deadline", "contract_value", "cpv")
TITLES = {
    "deadline": "Deadline for offers",
    "contract_value": "Estimated value",
    "cpv": "Main CPV code",
}
KEEP = 12
# Documents name many amounts. Only this wording means the value of the whole tender.
_WHOLE_VALUE = re.compile(
    r"valore (?:globale |complessivo |totale )?(?:stimato|dell.appalto|della concessione)"
    r"|importo (?:complessivo|globale) massimo",
    re.I,
)
_ONE_LOT = re.compile(r"\b(?:del|per il|ciascun|singolo) lotto\b|\blotto\s+(?:n\.?\s*)?\d", re.I)
# Notices and documents round differently, by a few cents or euros.
_ROUNDING = Decimal("0.001")
_CODE = (Path(__file__), *(Path(module.__file__) for module in (extractor, deadlines, tables)))
FACTS_VERSION = hashlib.sha256(b"".join(path.read_bytes() for path in _CODE)).hexdigest()[:16]


def saved_reader(pages):
    """Read pages that were extracted before, so tables and OCR do not run again."""
    by_file = {}
    for path, number, text in pages:
        by_file.setdefault(str(path), []).append(Page(number, text, "saved"))
    return by_file, lambda path: by_file[str(path)]


def notice_answers(pages):
    """Return {field: [answers, best first]} for the facts that a notice states too."""
    files, reader = saved_reader(pages)
    fields = extractor.extract(list(files), page_reader=reader)["fields"]
    # As in the extract command, a deadline with a time comes before a bare date.
    fields["deadline"].sort(key=lambda entry: -len(entry["value"]))
    result = {}
    for field in FIELDS:
        found = result[field] = []
        for entry in fields[field]:
            value = entry["value"]
            if field == "contract_value":
                value = str(extractor.amount_key(value))
            if value not in [answer["value"] for answer in found]:
                found.append(
                    dict(
                        field=field,
                        value=value,
                        quote=entry["evidence"],
                        source=entry["source"],
                        page=entry["page"],
                    )
                )
    return result


def create_facts(db):
    db.execute("""CREATE TABLE IF NOT EXISTS found_facts (
        tender_id TEXT PRIMARY KEY, version TEXT NOT NULL, key TEXT NOT NULL, facts TEXT NOT NULL)""")


def buyer_pages(pages):
    """Leave out our own summary of the notice, which would only confirm itself."""
    wanted = set(buyer_files([page[0] for page in pages]))
    return [page for page in pages if page[0] in wanted]


def load_facts(db, tender_id, pages):
    """Return the facts in the documents of a tender. Reading them again takes up to two seconds."""
    pages = buyer_pages(pages)
    if not pages:
        return {}
    key = pages_key(pages)
    try:
        row = db.execute(
            "SELECT facts FROM found_facts WHERE tender_id=? AND version=? AND key=?",
            (tender_id, FACTS_VERSION, key),
        ).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row:
        return json.loads(row[0])
    facts = {field: answers[:KEEP] for field, answers in notice_answers(pages).items()}
    waiting = db.execute("PRAGMA busy_timeout").fetchone()[0]
    try:
        db.execute("PRAGMA busy_timeout=300")
        create_facts(db)
        db.execute(
            "INSERT OR REPLACE INTO found_facts VALUES (?, ?, ?, ?)",
            (tender_id, FACTS_VERSION, key, json.dumps(facts, ensure_ascii=False)),
        )
    except sqlite3.OperationalError:
        pass  # Busy with an update. The next visit saves them.
    finally:
        db.execute(f"PRAGMA busy_timeout={int(waiting)}")
    return facts


def _first(answers, test):
    return next((answer for answer in answers if test(answer["value"])), None)


def _deadline(answers, official, history, published):
    # Laws and earlier procedures bring old dates along.
    first = min([step["published"] for step in history if step.get("published")] + [published or "9999"])
    answers = [answer for answer in answers if first == "9999" or answer["value"][:10] >= first[:10]]
    if not official:
        return ("documents_only", answers[0]) if answers else ("missing", None)
    found = _first(answers, lambda value: value == official) or _first(
        answers, lambda value: value == official[:10]
    )
    if found:
        return "same", found
    earlier = {step["deadline"] for step in history} - {official}
    found = _first(answers, lambda value: value in earlier or value in {day[:10] for day in earlier})
    if found:
        return "earlier", found
    return ("different", answers[0]) if answers else ("missing", None)


def _whole(answers):
    """Keep the amounts that are named as the value of the whole tender, not of one lot."""
    return [a for a in answers if _WHOLE_VALUE.search(a["quote"]) and not _ONE_LOT.search(a["quote"])]


def other_values(answers, answer):
    """Return other amounts that the documents also call the value of the whole tender."""
    if not answer:
        return []
    chosen = Decimal(answer["value"])
    return [a for a in _whole(answers) if abs(Decimal(a["value"]) - chosen) > chosen * _ROUNDING]


def _value(answers, official):
    whole = _whole(answers)
    if not official:
        return ("documents_only", whole[0]) if whole else ("missing", None)
    amount = Decimal(str(official))
    found = _first(answers, lambda value: abs(Decimal(value) - amount) <= amount * _ROUNDING)
    if found:
        return "same", found
    return ("different", whole[0]) if whole else ("missing", None)


def _cpv(answers, official):
    if not official:
        return ("documents_only", answers[0]) if answers else ("missing", None)
    # A document often names a more exact code of the same group.
    groups = [code[:8].rstrip("0") for code in official]
    found = _first(answers, lambda value: value[:8] in [code[:8] for code in official])
    found = found or _first(answers, lambda value: value.startswith(tuple(groups)))
    if found:
        return "same", found
    return ("different", answers[0]) if answers else ("missing", None)


def compare(answers, *, deadline=None, history=(), published=None, value=None, cpv=()):
    """Return one line for each fact: what the notice says, what the documents say, and whether they agree.

    States: same, earlier (the documents show a deadline that was moved since), different,
    documents_only and missing.
    """
    found = {
        "deadline": (_deadline(answers.get("deadline", []), deadline, history, published), deadline),
        "contract_value": (
            _value(answers.get("contract_value", []), value),
            value and str(Decimal(str(value))),
        ),
        "cpv": (_cpv(answers.get("cpv", []), list(cpv)), cpv[0] if cpv else None),
    }
    return [
        dict(
            field=field,
            title=TITLES[field],
            state=state,
            official=official,
            answer=answer,
            others=other_values(answers.get(field, []), answer) if field == "contract_value" else [],
        )
        for field, ((state, answer), official) in found.items()
    ]
