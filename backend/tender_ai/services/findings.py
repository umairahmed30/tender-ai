"""Everything we found in the documents of one tender that a person should check."""

import json
from pathlib import Path

from tender_ai.collector.file_choice import readable_name
from tender_ai.database.notices import details
from tender_ai.database.pages import create_pages, read_pages
from tender_ai.documents.document_kind import document_labels
from tender_ai.extraction.key_facts import compare, load_facts
from tender_ai.extraction.requirements import cached_requirements, describe
from tender_ai.services.checks import checks, item_key

# The documents and the official notice say different things.
CONFLICTS = ("different", "earlier")


def _place(answer, labels):
    source = answer["source"]
    return dict(
        source=labels.get(source) or readable_name(source),
        document=Path(source).name,
        page=answer["page"],
        excerpt=answer.get("excerpt") or answer.get("quote") or "",
    )


def findings(db, tender_id, official=None):
    """Return the facts and rules of a tender, each with its place, key and decision."""
    row = db.execute(
        "SELECT local_paths, publication_date, cpv_codes FROM tenders WHERE tender_id=?", (tender_id,)
    ).fetchone()
    if not row:
        raise LookupError("Unknown tender ID.")
    create_pages(db)
    pages = read_pages(db, tender_id)
    paths = json.loads(row[0] or "[]")
    first = {path: text for path, page, text in pages if page == 1}
    labels = document_labels({path: first.get(path) for path in paths})
    known = (official if official is not None else details(db)).get(tender_id, {})
    decided = checks(db, tender_id)

    facts = []
    for fact in compare(
        load_facts(db, tender_id, pages),
        deadline=known.get("deadline_at"),
        history=known.get("history", ()),
        published=row[1],
        value=known.get("estimated_value"),
        cpv=json.loads(row[2] or "[]"),
    ):
        answer = fact.pop("answer")
        entry = dict(
            kind=fact.pop("field"), **fact, detail=answer["value"] if answer else "", key="", check=None
        )
        if answer:
            entry |= _place(answer, labels)
            # A new official date also needs a new look, although the document is the same.
            entry["key"] = item_key(entry["kind"], f"{entry['detail']}|{fact['official']}", answer["quote"])
            entry["check"] = decided.get(entry["key"])
        facts.append(entry)

    rules = []
    for item in cached_requirements(pages):
        entry = dict(kind=item["kind"], title=item["title"], detail=describe(item), **_place(item, labels))
        entry["key"] = item_key(entry["kind"], entry["detail"], entry["excerpt"])
        entry["check"] = decided.get(entry["key"])
        rules.append(entry)

    current = {entry["key"] for entry in (*facts, *rules)}
    return dict(
        pages=pages,
        labels=labels,
        facts=facts,
        rules=rules,
        outdated=[check for key, check in decided.items() if key not in current],
    )


def find(found, key):
    """Return one finding by its key, or None."""
    return next((entry for entry in (*found["facts"], *found["rules"]) if key and entry["key"] == key), None)


def is_conflict(entry):
    """A person who confirms what the document says has not solved the contradiction yet."""
    decided = entry["check"] and entry["check"]["result"]
    return entry.get("state") in CONFLICTS and decided not in ("wrong", "settled")


def progress(found):
    """Count what is checked. The same finding can stand in two files and then counts once."""
    entries = {entry["key"]: entry for entry in (*found["facts"], *found["rules"]) if entry["key"]}
    return dict(
        total=len(entries),
        checked=sum(bool(entry["check"]) for entry in entries.values()),
        wrong=sum(bool(entry["check"]) and entry["check"]["result"] == "wrong" for entry in entries.values()),
        conflicts=sum(is_conflict(entry) for entry in entries.values()),
    )
