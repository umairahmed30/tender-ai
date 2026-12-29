"""Explain why a tender has no buyer documents, and what a person can do about it."""

import json
import re
import sqlite3
from html import unescape

from tender_ai.collector.batch import buyer_links
from tender_ai.collector.outcomes import has_documents, problem
from tender_ai.database.notices import details, is_open, repeated
from tender_ai.services import bids

# The next update has a good chance with these. The others need a person. A site that did not
# answer is tried again too, but many of them only answer in Italy.
LATER = ("not_visited", "not_yet")


def kind_of(result, pages):
    """Say why documents are missing. `pages` are the buyer's pages, `result` the last visit."""
    if not pages:
        return "no_link"
    return problem(result) if result else "not_visited"


def last_results(db, tender_id=None):
    """Map each visited tender, or only one, to the result of its newest visit."""
    query, wanted = "SELECT tender_id, result FROM collection_results", ()
    if tender_id:
        query, wanted = query + " WHERE tender_id = ?", (tender_id,)
    try:
        # A later visit replaces an earlier one, and only that one needs decoding.
        rows = dict(db.execute(query + " ORDER BY batch_id", wanted))
    except sqlite3.OperationalError:
        return {}
    return {tender: json.loads(result) for tender, result in rows.items()}


def web_pages(links, facts):
    """Return the buyer's pages that a person can open. `facts` are the official details of the tender."""
    urls = buyer_links(json.loads(links or "{}"), None) or facts.get("buyer_pages", [])
    return [url for url in urls if re.match(r"https?://", str(url), re.I)]


def reason(db, tender_id, paths, facts):
    """Say why one tender has no documents. Returns None when it has some."""
    if has_documents(paths):
        return None
    links = db.execute("SELECT doc_urls FROM tenders WHERE tender_id = ?", (tender_id,)).fetchone()[0]
    return kind_of(last_results(db, tender_id).get(tender_id), web_pages(links, facts))


def waiting(db):
    """List open tenders without documents: running bids first, then the closest deadline."""
    results, official, hidden, following = last_results(db), details(db), repeated(db), bids.statuses(db)
    found = []
    for tender_id, title, buyer, links, paths in db.execute(
        "SELECT tender_id, title, buyer, doc_urls, local_paths FROM tenders"
    ):
        facts = official.get(tender_id, {})
        deadline = facts.get("deadline_at")
        if tender_id in hidden or has_documents(json.loads(paths or "[]")):
            continue
        if deadline and not is_open(deadline):
            continue
        pages = web_pages(links, facts)
        found.append(
            dict(
                tender_id=tender_id,
                title=unescape(title or ""),
                buyer=unescape(buyer or ""),
                deadline=deadline,
                kind=kind_of(results.get(tender_id), pages),
                page=pages[0] if pages else None,
                bid_status=following.get(tender_id),
            )
        )
    running = bids.running(db)
    found.sort(key=lambda row: (row["tender_id"] not in running, row["deadline"] or "9999", row["tender_id"]))
    return found
