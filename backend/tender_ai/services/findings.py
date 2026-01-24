"""Everything we found in the documents of one tender that a person should check."""

import json
from pathlib import Path

from tender_ai.collector.file_choice import readable_name
from tender_ai.database.notices import details
from tender_ai.database.pages import create_pages, read_pages
from tender_ai.documents.document_kind import document_labels
from tender_ai.extraction.award import find_award
from tender_ai.extraction.key_facts import buyer_pages, compare, load_facts
from tender_ai.extraction.lots import find_lots, unclear
from tender_ai.extraction.requirements import cached_requirements, describe
from tender_ai.services.checks import checks, item_key

# The documents and the official notice say different things.
CONFLICTS = ("different", "earlier")


def place_of(answer, labels):
    """Say where a value stands: the kind of document, its file, the page and the words."""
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
            kind=fact.pop("field"),
            others=[dict(value=other["value"], **place_of(other, labels)) for other in fact.pop("others")],
            **fact,
            detail=answer["value"] if answer else "",
            key="",
            check=None,
        )
        if answer:
            entry |= place_of(answer, labels)
            # A new official date also needs a new look, although the document is the same.
            entry["key"] = item_key(entry["kind"], f"{entry['detail']}|{fact['official']}", answer["quote"])
            entry["check"] = decided.get(entry["key"])
        facts.append(entry)

    def rule(item, detail):
        entry = dict(kind=item["kind"], title=item["title"], detail=detail, **place_of(item, labels))
        entry["key"] = item_key(entry["kind"], entry["detail"], entry["excerpt"])
        entry["check"] = decided.get(entry["key"])
        return entry

    rules = [rule(item, describe(item)) for item in cached_requirements(pages)]
    own = buyer_pages(pages)
    award = [{**rule(item, item["detail"]), "unclear": item["unclear"]} for item in find_award(own)]
    current = {entry["key"] for entry in (*facts, *rules, *award)}
    return dict(
        pages=pages,
        labels=labels,
        facts=facts,
        rules=rules,
        award=award,
        lots=_lots(find_lots(own), labels),
        outdated=[check for key, check in decided.items() if key not in current],
    )


def _lots(found, labels):
    """Give each amount and deadline of a lot the name of its document."""

    def places(entries):
        return [
            dict(name=entry["name"], value=entry["value"], **place_of(entry, labels)) for entry in entries
        ]

    return [
        dict(
            lot=lot["lot"],
            cig=lot["cig"],
            amounts=places(lot["amounts"]),
            deadlines=places(lot["deadlines"]),
            unclear=unclear(lot["amounts"]) or unclear(lot["deadlines"]),
        )
        for lot in found
    ]


def _checkable(found):
    return (*found["facts"], *found["rules"], *found["award"])


def find(found, key):
    """Return one finding by its key, or None."""
    return next((entry for entry in _checkable(found) if key and entry["key"] == key), None)


def is_conflict(entry):
    """A person who confirms what the document says has not solved the contradiction yet."""
    decided = entry["check"] and entry["check"]["result"]
    return entry.get("state") in CONFLICTS and decided not in ("wrong", "settled")


def progress(found):
    """Count what is checked. The same finding can stand in two files and then counts once."""
    entries = {entry["key"]: entry for entry in _checkable(found) if entry["key"]}
    return dict(
        total=len(entries),
        checked=sum(bool(entry["check"]) for entry in entries.values()),
        wrong=sum(bool(entry["check"]) and entry["check"]["result"] == "wrong" for entry in entries.values()),
        conflicts=sum(is_conflict(entry) for entry in entries.values()),
    )
