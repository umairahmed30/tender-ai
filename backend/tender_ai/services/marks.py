"""Conflicts and checks of several tenders at once, for the list of tenders."""

import threading
from collections import OrderedDict

from tender_ai.extraction.key_facts import FACTS_VERSION
from tender_ai.services.checks import checks
from tender_ai.services.findings import findings, progress

KEPT = 2000
_marks, _lock = OrderedDict(), threading.Lock()


def marks(db, tender_ids, official):
    """Return {tender ID: progress} for the tenders whose documents were already read.

    Reading documents for the first time takes seconds, so a list never does that.
    """
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not tender_ids or not {"found_facts", "document_pages"} <= tables:
        return {}
    places = ",".join("?" * len(tender_ids))
    ready = db.execute(
        "SELECT f.tender_id, f.key, t.local_paths FROM found_facts f JOIN tenders t USING (tender_id) "
        f"WHERE f.version=? AND f.tender_id IN ({places})",
        (FACTS_VERSION, *tender_ids),
    ).fetchall()
    path, result = db.execute("PRAGMA database_list").fetchone()[2], {}
    for tender_id, facts_key, paths in ready:
        facts = official.get(tender_id, {})
        state = (path, facts_key, paths, repr(facts.get("history")), facts.get("estimated_value"))
        state += (repr(sorted(checks(db, tender_id).items())),)
        with _lock:
            kept = _marks.get(tender_id)
        if not kept or kept[0] != state:
            kept = state, progress(findings(db, tender_id, official))
            with _lock:
                _marks[tender_id] = kept
                while len(_marks) > KEPT:
                    _marks.popitem(last=False)
        result[tender_id] = kept[1]
    return result
