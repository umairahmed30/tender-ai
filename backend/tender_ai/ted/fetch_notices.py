"""Fetch Italian TED notices and store them in SQLite.

The TED Search API is queried with expert-search syntax. Every response is
saved under data/raw/ted/<run>/ before any row is inserted, so a run can be
re-parsed later without calling the API again. tender_id is the primary key,
which makes repeated runs idempotent (duplicates are ignored).
"""

import json
import logging
import time
from datetime import datetime, timezone

import requests

from tender_ai.core.config import RAW_DIR, TED_SEARCH_URL
from tender_ai.database.connection import database

logger = logging.getLogger(__name__)

# Only the fields needed by extraction, matching and document collection.
FIELDS = [
    "publication-number",
    "publication-date",
    "notice-title",
    "buyer-name",
    "links",
    "notice-type",
    "deadline-receipt-tender-date-lot",
    "BT-15-Lot",
    "classification-cpv",
    "place-of-performance",
    "procedure-identifier",
    "deadline-receipt-tender-time-lot",
]


def pick_text(field_value) -> str:
    """Return one readable value from TED's string/list/language-map fields.

    TED returns some fields as plain strings, some as lists of strings, and some
    as maps keyed by language code. Prefer Italian, then English, then whatever
    language happens to be first.
    """
    if isinstance(field_value, str):
        return field_value
    if isinstance(field_value, list) and field_value:
        return pick_text(field_value[0])
    if isinstance(field_value, dict) and field_value:
        val = field_value.get("ita") or field_value.get("eng") or next(iter(field_value.values()))
        return pick_text(val)
    return ""


def string_list(value):
    """Return unique non-empty strings from a TED scalar/list/language-map field."""
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, dict):
        items = [pick_text(v) for v in value.values()]
    elif isinstance(value, list):
        items = []
        for item in value:
            if isinstance(item, (str, dict, list)):
                items.extend(string_list(item))
            elif item is not None:
                items.append(str(item))
    else:
        items = [str(value)]
    return list(dict.fromkeys(item.strip() for item in items if item and item.strip()))


def save_notice(conn, item, raw_file, queue, source="ted"):
    """Insert a notice once. Return its ID only if this run created a new row."""
    tender_id = item.get("publication-number")
    if not tender_id:
        return None

    # One row per tender. The buyer-portal links (BT-15-Lot) are merged
    # into the stored links so document collection can find them later.
    cur = conn.execute(
        """
        INSERT INTO tenders (
            tender_id, source, publication_date, title, buyer, doc_urls, raw_path,
            notice_type, cpv_codes, place_of_performance
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(tender_id) DO NOTHING
        """,
        (
            tender_id,
            source,
            pick_text(item.get("publication-date")),
            pick_text(item.get("notice-title")),
            pick_text(item.get("buyer-name")),
            json.dumps(
                {**item.get("links", {}), "buyer_pages": item.get("BT-15-Lot", [])}, ensure_ascii=False
            ),
            str(raw_file),
            pick_text(item.get("notice-type")),
            json.dumps(string_list(item.get("classification-cpv")), ensure_ascii=False),
            json.dumps(string_list(item.get("place-of-performance")), ensure_ascii=False),
        ),
    )
    if not cur.rowcount:
        return None
    if queue:
        conn.execute("UPDATE tenders SET download_status='batch_queued' WHERE tender_id=?", (tender_id,))
    return tender_id


def ingest_ted(query: str, max_pages: int = 3, limit: int = 50, target=None, accept=None):
    """Run a TED search and insert unseen notices.

    Returns the IDs of newly inserted tenders. When `target` is set, stop once
    that many new notices have been collected (used by the batch collector).
    `accept` can reject a raw notice before it is stored.
    """
    new_ids = []
    # Keep each run's raw responses separate so data is never overwritten.
    run_dir = RAW_DIR / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_dir.mkdir(parents=True)
    with database(initialize=True) as conn:
        # Fetch page by page; TED counts pages from 1.
        for page in range(1, max_pages + 1):
            body = {
                "query": query,
                "fields": FIELDS,
                "page": page,
                "limit": limit,
            }
            resp = requests.post(TED_SEARCH_URL, json=body, timeout=30)
            if resp.status_code == 400:
                raise ValueError(f"TED rejected the search: {resp.json().get('error', resp.reason)}")
            resp.raise_for_status()
            payload = resp.json()

            # Store the untouched API response first: parsing happens afterwards.
            raw_file = run_dir / f"page_{page}.json"
            raw_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

            notices = payload.get("notices", [])
            if not notices:
                logger.info("No more notices returned.")
                break

            inserted = 0
            for item in notices:
                if accept and not accept(item):
                    continue
                tender_id = save_notice(conn, item, raw_file, queue=target is not None)
                if tender_id:
                    inserted += 1
                    new_ids.append(tender_id)
                    if target is not None and len(new_ids) >= target:
                        break

            conn.commit()
            logger.info("page=%s fetched=%s inserted=%s", page, len(notices), inserted)
            # Stop early on a short page (last page) or when the target is reached.
            if (target is not None and len(new_ids) >= target) or len(notices) < limit:
                break
            time.sleep(1.5)  # Stay within TED's fair-usage limits.

    return new_ids
