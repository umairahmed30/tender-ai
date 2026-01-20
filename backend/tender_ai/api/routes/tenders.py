"""The list of tenders, one tender with all it holds, and questions about it."""

import logging
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from tender_ai.ai.semantic import encoder
from tender_ai.api.common import (
    TENDER_SELECT,
    Database,
    escape_like,
    index_expressions,
    parse_list,
    saved_deadlines,
    summary_from_row,
    table_names,
)
from tender_ai.api.models import (
    AskResponse,
    Clause,
    DocumentSummary,
    MissingList,
    QuestionRequest,
    TenderDetail,
    TenderList,
)
from tender_ai.collector.file_choice import added_by_hand
from tender_ai.database.notices import (
    added_at,
    buyer_files,
    details,
    is_open,
    latest_deadlines,
    repeated,
    rome_now,
    saved_codes,
)
from tender_ai.documents.document_text import ERRORS, SUPPORTED
from tender_ai.rag.ask import answer_tender
from tender_ai.services import activity, bids, missing, reading
from tender_ai.services.findings import findings, progress

router = APIRouter()
logger = logging.getLogger(__name__)


def get_encoder() -> Any:
    """Load the local embedding model or report that it is unavailable."""
    try:
        return encoder()
    except (ImportError, FileNotFoundError, OSError, RuntimeError) as exc:
        logger.warning("Local AI model unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Local AI model is unavailable. Run setup-ai before asking questions.",
        ) from exc


@router.get("/tenders", response_model=TenderList, tags=["tenders"])
def list_tenders(
    db: Database,
    q: Annotated[str | None, Query(max_length=200, description="Search text")] = None,
    status: Annotated[str | None, Query(max_length=64, description="Download status")] = None,
    open_only: Annotated[bool, Query(description="Hide tenders whose deadline has passed")] = False,
    with_documents: Annotated[bool, Query(description="Only tenders with buyer documents")] = False,
    source: Annotated[Literal["ted", "anac"] | None, Query(description="Where the notice is from")] = None,
    added_since: Annotated[date | None, Query(description="Only tenders saved here since this day")] = None,
    sort: Annotated[Literal["published", "deadline", "value"], Query()] = "published",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TenderList:
    pages, chunks = index_expressions(db)
    where: list[str] = []
    params: list[Any] = []
    if q and q.strip():
        pattern = f"%{escape_like(q.strip().casefold())}%"
        columns = (
            "t.tender_id",
            "t.title",
            "t.buyer",
            "t.cpv_codes",
            "t.place_of_performance",
        )
        fits = [f"LOWER(COALESCE({column}, '')) LIKE ? ESCAPE '\\'" for column in columns]
        fits.append("t.tender_id IN (SELECT tender_id FROM tender_codes WHERE LOWER(cig) LIKE ? ESCAPE '\\')")
        where.append("(" + " OR ".join(fits) + ")")
        params.extend([pattern] * len(fits))
    if status:
        where.append("t.download_status = ?")
        params.append(status)
    if source:
        where.append("LOWER(t.source) = ?")
        params.append(source)
    clause = " WHERE " + " AND ".join(where) if where else ""
    latest, official, hidden = latest_deadlines(db), details(db), repeated(db)
    matches = db.execute(
        "SELECT t.tender_id, t.local_paths, t.raw_path FROM tenders t"
        + clause
        + " ORDER BY t.publication_date DESC, t.tender_id",
        params,
    ).fetchall()

    def last_day(tid: str, raw_path: str | None) -> str:
        return (latest.get(tid) or saved_deadlines(raw_path, tid) or [""])[-1]

    today = rome_now()[:10]
    found = []
    for tid, local_paths, raw_path in matches:
        if tid in hidden or (with_documents and not buyer_files(parse_list(local_paths))):
            continue
        if added_since and (added_at(raw_path) or "") < added_since.isoformat():
            continue
        day = last_day(tid, raw_path)
        closing = official.get(tid, {}).get("deadline_at") or day
        if open_only and closing and not is_open(closing):
            continue
        found.append((tid, day))
    if sort == "deadline":
        # Upcoming deadlines first, then unknown ones, then those already passed.
        found.sort(key=lambda item: (0 if item[1] >= today else 1 if not item[1] else 2, item[1]))
    elif sort == "value":
        found.sort(key=lambda item: -(official.get(item[0], {}).get("estimated_value") or 0))
    shown = [tid for tid, _ in found[offset : offset + limit]]
    rows = db.execute(
        TENDER_SELECT.format(pages=pages, chunks=chunks)
        + f" WHERE t.tender_id IN ({','.join('?' * len(shown))})",
        shown,
    ).fetchall()
    by_id = {row[0]: row for row in rows}
    items = [summary_from_row(by_id[tid], latest, official) for tid in shown]
    following = bids.statuses(db)
    for item in items:
        item.bid_status = following.get(item.tender_id)
    total = len(found)
    return TenderList(items=items, total=total, limit=limit, offset=offset)


@router.get("/missing", response_model=MissingList, tags=["documents"])
def list_missing(
    db: Database,
    group: Literal["person", "update"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MissingList:
    """List the open tenders without buyer documents, with the reason and the page to visit.

    `person` keeps those that need a visit by hand, `update` those that the next update tries.
    """
    groups = {"person": [], "update": []}
    found = missing.waiting(db)
    for row in found:
        groups["update" if row["kind"] in missing.LATER else "person"].append(row)
    rows = groups[group] if group else found
    return MissingList(
        items=rows[offset : offset + limit],
        total=len(rows),
        counts={name: len(items) for name, items in groups.items()},
    )


@router.get("/tenders/{tender_id}", response_model=TenderDetail, tags=["tenders"])
def get_tender(
    tender_id: str,
    db: Database,
) -> TenderDetail:
    pages, chunks = index_expressions(db)
    row = db.execute(
        TENDER_SELECT.format(pages=pages, chunks=chunks) + " WHERE t.tender_id = ?",
        (tender_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Unknown tender ID.")
    latest, official = latest_deadlines(db), details(db)
    summary = summary_from_row(row, latest, official)
    facts = official.get(tender_id, {})
    tables = table_names(db)
    pages_by_path: dict[str, int] = {}
    chunks_by_path: dict[str, int] = {}
    if "document_pages" in tables:
        pages_by_path = dict(
            db.execute(
                "SELECT path, COUNT(*) FROM document_pages WHERE tender_id = ? GROUP BY path",
                (tender_id,),
            )
        )
    if "page_chunks" in tables:
        chunks_by_path = dict(
            db.execute(
                "SELECT path, COUNT(*) FROM page_chunks WHERE tender_id = ? GROUP BY path",
                (tender_id,),
            )
        )
    reading_now, problems = reading.reader.state(tender_id)
    found = findings(db, tender_id, official)
    paths, labels = parse_list(row[8]), found["labels"]
    readable = [path for path in paths if Path(path).suffix.lower() in SUPPORTED]
    documents = []
    for path in paths:
        file_path = Path(path)
        documents.append(
            DocumentSummary(
                name=file_path.name,
                type=file_path.suffix.lstrip(".").lower() or "file",
                pages=pages_by_path.get(path, 0),
                chunks=chunks_by_path.get(path, 0),
                label=labels[path],
                added_by_hand=added_by_hand(path),
            )
        )
    clauses = [Clause(**rule) for rule in found["rules"]]
    bid = bids.tracked(db).get(tender_id)
    summary.bid_status = bid and bid["status"]
    return TenderDetail(
        **summary.model_dump(),
        bid=bid,
        reading=reading_now,
        reading_problems=problems,
        unread_documents=sum(path not in pages_by_path for path in buyer_files(readable)),
        eligibility=[clause for clause in clauses if not clause.kind.startswith("penalty")],
        penalties=[clause for clause in clauses if clause.kind.startswith("penalty")],
        facts=found["facts"],
        progress=progress(found),
        outdated=found["outdated"],
        activity=activity.history(db, tender_id),
        deadlines=latest.get(tender_id) or saved_deadlines(row[9], tender_id),
        documents=documents,
        cig=saved_codes(db, tender_id),
        missing=missing.reason(db, tender_id, paths, facts),
        **{
            key: facts[key]
            for key in (
                "history",
                "durations",
                "description",
                "requirements",
                "guarantee",
                "buyer_pages",
                "notice_url",
            )
            if key in facts
        },
    )


@router.post(
    "/tenders/{tender_id}/questions",
    response_model=AskResponse,
    tags=["questions"],
)
def ask_question(
    tender_id: str,
    request: QuestionRequest,
    db: Database,
    local_encoder: Annotated[Any, Depends(get_encoder)],
) -> AskResponse:
    try:
        result = answer_tender(
            db,
            tender_id,
            request.question,
            local_encoder,
            top_k=request.top_k,
            min_score=request.min_score,
            use_llm=request.use_llm,
            refresh=request.refresh,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ERRORS as exc:
        logger.warning("Could not prepare documents for %s: %s", tender_id, exc)
        detail = str(exc)
        if detail not in {
            "This tender has no downloaded PDFs or supported documents.",
            "Stored document paths are not valid JSON.",
        }:
            detail = "Saved documents could not be read for this tender."
        raise HTTPException(status_code=409, detail=detail) from exc
    return AskResponse(**result)
