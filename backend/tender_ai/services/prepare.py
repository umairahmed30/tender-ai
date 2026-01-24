"""Do slow work during the update, so that searches and questions answer quickly."""

import json
import logging
import time

from tender_ai.ai.semantic import encoder
from tender_ai.database.connection import database
from tender_ai.database.notices import buyer_files, latest_deadlines, rome_now
from tender_ai.database.pages import create_pages, read_pages
from tender_ai.extraction.requirements import pages_key
from tender_ai.extraction.saved_rules import load_rules, save_rules
from tender_ai.rag.semantic_search import build_index

logger = logging.getLogger(__name__)


def prepare_rules_of(tender_id):
    """Find and save the rules of one tender whose documents were just read."""
    with database(initialize=True) as db:
        if pages := read_pages(db, tender_id):
            save_rules(db, {tender_id: pages})


def prepare_rules():
    """Find and save the rules in documents that are new or changed. Returns how many tenders had some."""
    count = 0
    with database(initialize=True) as db:
        create_pages(db)
        saved = load_rules(db)
        ids = [row[0] for row in db.execute("SELECT tender_id FROM tenders ORDER BY tender_id")]
        for tid in ids:
            pages = read_pages(db, tid)
            if pages and saved.get(tid) != pages_key(pages):
                save_rules(db, {tid: pages})
                db.commit()  # Release the write lock after each tender.
                count += 1
    return count


def prepare_answers(progress=None, first=(), limit=None):
    """Index the documents of open tenders for questions. Returns how many tenders were indexed.

    Tenders with only the official notice are skipped: one page is quick to index
    when somebody asks about it. Tenders in ``first`` go before the others, which
    follow by deadline. After ``limit`` seconds the rest waits for the next update,
    or for the first question about it.
    """
    try:
        model = encoder()
    except (ImportError, FileNotFoundError, OSError, RuntimeError) as exc:
        print(f"Questions are not prepared, because the local AI model is not available: {exc}")
        return 0
    today = rome_now()[:10]
    with database(initialize=True) as db:
        latest = latest_deadlines(db)
        rows = db.execute("SELECT tender_id, local_paths FROM tenders ORDER BY tender_id").fetchall()
        ids = [
            tid
            for tid, paths in rows
            if buyer_files(json.loads(paths or "[]")) and max(latest.get(tid) or ["9999"]) >= today
        ]
        first = set(first)
        ids.sort(key=lambda tid: (tid not in first, max(latest.get(tid) or ["9999"]), tid))
        end = time.monotonic() + limit if limit else float("inf")
        count = 0
        for done, tid in enumerate(ids, 1):
            if time.monotonic() >= end:
                logger.info("%s tenders are left to prepare for questions", len(ids) - done + 1)
                break
            before = db.total_changes
            try:
                build_index(db, tid, model)
                db.commit()
                count += db.total_changes > before
            except Exception:
                db.rollback()
                logger.exception("Could not prepare %s for questions", tid)
            if progress:
                progress(done, len(ids))
    return count
