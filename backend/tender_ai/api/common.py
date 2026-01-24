"""What several parts of the API share: the database, the person, and the short form of a tender."""

import json
import sqlite3
from html import unescape
from pathlib import Path
from typing import Annotated, Any, Iterator
from urllib.parse import unquote

from fastapi import Depends, Header, HTTPException, Request

from tender_ai.api.models import TenderSummary
from tender_ai.database.connection import database
from tender_ai.database.notices import added_at, buyer_files
from tender_ai.matching.engine import read_notices
from tender_ai.matching.services import notice_deadlines
from tender_ai.services import activity

WORKS, FIRST_SERVICE = "45", "50"
TENDER_SELECT = """
    SELECT t.tender_id, t.title, t.buyer, t.publication_date, t.notice_type,
           t.cpv_codes, t.place_of_performance, t.download_status,
           t.local_paths, t.raw_path, {pages} AS indexed_pages, {chunks} AS indexed_chunks
    FROM tenders t
"""


def get_db() -> Iterator[sqlite3.Connection]:
    """Open one database connection per request, applying schema migrations."""
    with database(initialize=True, check_same_thread=False) as db:
        yield db


# "function" saves the changes before the answer is sent. By default FastAPI does it
# afterwards, so a page that reloads at once could still read the old data.
Database = Annotated[sqlite3.Connection, Depends(get_db, scope="function")]


def get_person(x_person: Annotated[str, Header(max_length=600)] = "") -> str:
    """Read who is making a change, for the history. Names are URL-encoded and not verified."""
    return " ".join(unquote(x_person).split())[: activity.MAX_NAME]


Person = Annotated[str, Depends(get_person)]


def require_type(expected: str):
    """Accept only this content type.

    Another website open in the same browser can send plain forms to a local
    server without asking. It cannot send these types, so it cannot change data.
    """

    def check(request: Request) -> None:
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != expected:
            raise HTTPException(status_code=415, detail=f"Send this request as {expected}.")

    return check


def parse_list(value: Any) -> list[str]:
    """Decode a JSON-encoded list field while tolerating plain strings."""
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if item is not None]
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    if isinstance(parsed, list):
        return [str(item) for item in parsed if item is not None]
    if isinstance(parsed, str):
        return [parsed]
    return []


def table_names(db: sqlite3.Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def index_expressions(db: sqlite3.Connection) -> tuple[str, str]:
    """Return the SQL that counts the pages and chunks of a tender. A new database has neither table yet."""
    tables = table_names(db)
    pages = (
        "(SELECT COUNT(*) FROM document_pages p WHERE p.tender_id = t.tender_id)"
        if "document_pages" in tables
        else "0"
    )
    chunks = (
        "(SELECT COUNT(*) FROM page_chunks c WHERE c.tender_id = t.tender_id)"
        if "page_chunks" in tables
        else "0"
    )
    return pages, chunks


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def saved_deadlines(raw_path: str | None, tender_id: str) -> list[str]:
    if not raw_path:
        return []
    return notice_deadlines(read_notices(str(raw_path)).get(tender_id, {}))


def closing_time(
    tender_id: str,
    raw_path: str | None,
    latest: dict[str, list[str]],
    official: dict[str, dict[str, Any]],
) -> tuple[str, str]:
    """Return the last day for offers, and the same with the official time when it is known."""
    day = (latest.get(tender_id) or saved_deadlines(raw_path, tender_id) or [""])[-1]
    return day, official.get(tender_id, {}).get("deadline_at") or day


def contract_kind(cpv_codes: list[str]) -> str | None:
    """Tell works, services and supplies apart by the first two digits of the main CPV code."""
    division = cpv_codes[0][:2] if cpv_codes else ""
    if division == WORKS:
        return "works"
    return ("services" if division >= FIRST_SERVICE else "supplies") if division else None


def summary_from_row(
    row: tuple[Any, ...], latest: dict[str, list[str]], official: dict[str, dict[str, Any]]
) -> TenderSummary:
    """Turn a row of TENDER_SELECT into what a list shows. ``latest`` and ``official`` hold the notice data."""
    (
        tender_id,
        title,
        buyer,
        publication_date,
        notice_type,
        cpv_codes,
        place_of_performance,
        download_status,
        local_paths,
        raw_path,
        indexed_pages,
        indexed_chunks,
    ) = row
    days = latest.get(tender_id) or saved_deadlines(raw_path, tender_id)
    facts = official.get(tender_id, {})
    return TenderSummary(
        tender_id=tender_id,
        title=unescape(title) if title else title,
        buyer=unescape(buyer) if buyer else buyer,
        publication_date=publication_date,
        notice_type=notice_type,
        cpv_codes=parse_list(cpv_codes),
        kind=contract_kind(parse_list(cpv_codes)),
        place_of_performance=parse_list(place_of_performance),
        download_status=download_status,
        deadline=days[-1] if days else None,
        deadline_at=facts.get("deadline_at"),
        deadline_changes=max(0, len(facts.get("history", [])) - 1),
        estimated_value=facts.get("estimated_value"),
        currency=facts.get("currency", "EUR"),
        document_count=len(buyer_files(parse_list(local_paths))),
        indexed_pages=indexed_pages,
        indexed_chunks=indexed_chunks,
        added_at=added_at(raw_path),
    )


def saved_pdf(db: sqlite3.Connection, tender_id: str, name: str) -> Path:
    """Find a saved PDF by its file name. Only files listed for this tender can be opened."""
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()
    for path in parse_list(row[0]) if row else []:
        file = Path(path)
        if file.name == name and file.suffix.lower() == ".pdf" and file.is_file():
            return file
    raise HTTPException(status_code=404, detail="This PDF is not saved.")
