"""How well each saved tender fits a saved company, for the list of tenders."""

import json
import threading
from collections import OrderedDict

from tender_ai.database.notices import latest_deadlines, rome_now
from tender_ai.extraction.requirements import cached_requirements
from tender_ai.matching.engine import evaluate_database
from tender_ai.matching.requirement_checks import CHECKS, compare_with_tender
from tender_ai.services.alerts import create_tables

# Matching reads every tender and takes about a second, so results are kept until data changes.
KEPT = 8
_results, _lock = OrderedDict(), threading.Lock()


def _state(db):
    """Describe the saved data in a few numbers that change whenever a result could change."""
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    state = [rome_now()[:10], db.execute("PRAGMA database_list").fetchone()[2]]
    state += db.execute("SELECT COUNT(*), MAX(rowid), TOTAL(LENGTH(local_paths)) FROM tenders").fetchone()
    if "notice_details" in tables:
        state += db.execute("SELECT COUNT(*), MAX(updated_at) FROM notice_details").fetchone()
    if "document_pages" in tables:
        state += db.execute("SELECT COUNT(*) FROM document_pages").fetchone()
    return state


def _profile(db, company_id):
    """Return the saved profile as text. The text is also part of the key of kept results."""
    create_tables(db)
    row = db.execute("SELECT profile FROM companies WHERE id=?", (company_id,)).fetchone()
    if not row:
        raise LookupError("This company is no longer saved.")
    return row[0]


def fit(db, company_id, tender_id):
    """Return how one tender fits, with the reasons. Raises LookupError for an unknown company."""
    profile = json.loads(_profile(db, company_id))
    found = evaluate_database(db, profile, tender_id=tender_id, read_rejected=False)
    return {key: found[0][key] for key in ("decision", "score", "signals")} if found else None


def check_rules(db, company_id, tender_id, found, facts):
    """Compare each rule of a tender with a saved company, leaving out those marked as wrong.

    ``found`` comes from findings(), and ``facts`` are the official facts of the notice.
    """
    profile = json.loads(_profile(db, company_id))
    title, published, codes = db.execute(
        "SELECT title, publication_date, cpv_codes FROM tenders WHERE tender_id=?", (tender_id,)
    ).fetchone()
    items, places = [], []
    for item, rule in zip(cached_requirements(found["pages"]), found["rules"], strict=True):
        if item["kind"] in CHECKS and not (rule["check"] and rule["check"]["result"] == "wrong"):
            items.append(item)
            places.append({name: rule[name] for name in ("source", "document", "key")})
    result = dict(title=title or "", codes=json.loads(codes or "[]"), publication_date=published, rules=items)
    result["deadline"] = (latest_deadlines(db).get(tender_id) or [None])[-1]
    checked = compare_with_tender(result, facts, profile, rome_now()[:10])
    return [{**check, **place} for check, place in zip(checked, places, strict=True)]


def fits(db, company_id):
    """Return {tender ID: {decision, score}} for a company. Raises LookupError for an unknown one."""
    profile = _profile(db, company_id)
    key = (profile, *_state(db))
    with _lock:
        if key not in _results:
            found = evaluate_database(db, json.loads(profile), read_rejected=False)
            _results[key] = {
                item["tender_id"]: dict(decision=item["decision"], score=item["score"]) for item in found
            }
            while len(_results) > KEPT:
                _results.popitem(last=False)
        _results.move_to_end(key)
        return _results[key]
