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
    closing_time,
    contract_kind,
    escape_like,
    index_expressions,
    parse_list,
    saved_deadlines,
    summary_from_row,
    table_names,
)
from tender_ai.api.models import (
    AskResponse,
    BidCheck,
    Clause,
    DocumentSummary,
    Fit,
    MissingList,
    Progress,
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
from tender_ai.matching.engine import DECISION_ORDER
from tender_ai.rag.ask import answer_tender
from tender_ai.services import activity, bids, missing, reading, tasks
from tender_ai.services.alerts import FITTING
from tender_ai.services.findings import findings, place_of, progress
from tender_ai.services.fit import check_rules, fit, fits
from tender_ai.services.hidden import hidden as hidden_ids
from tender_ai.services.hidden import hide, show
from tender_ai.services.marks import marks
from tender_ai.services.readiness import readiness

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


def fit_order(result: dict[str, Any] | None) -> tuple[int, int]:
    return (DECISION_ORDER.get(result["decision"], 9), -result["score"]) if result else (9, 0)


def in_region(places: list[str], region: str) -> bool:
    """Compare NUTS codes. "none" finds the tenders that only name the country or nothing."""
    if region == "none":
        return not any(len(place) >= 4 and place.startswith("IT") for place in places if place != "ITA")
    return any(place.startswith(region) for place in places)


@router.get("/tenders", response_model=TenderList, tags=["tenders"])
def list_tenders(
    db: Database,
    q: Annotated[str | None, Query(max_length=200, description="Search text")] = None,
    status: Annotated[str | None, Query(max_length=64, description="Download status")] = None,
    open_only: Annotated[bool, Query(description="Hide tenders whose deadline has passed")] = False,
    with_documents: Annotated[bool, Query(description="Only tenders with buyer documents")] = False,
    source: Annotated[Literal["ted", "anac"] | None, Query(description="Where the notice is from")] = None,
    added_since: Annotated[date | None, Query(description="Only tenders saved here since this day")] = None,
    region: Annotated[
        str | None, Query(pattern=r"^(IT[A-Z]\d|none)$", description="NUTS code such as ITC4, or none")
    ] = None,
    kind: Annotated[Literal["works", "services", "supplies"] | None, Query()] = None,
    min_value: Annotated[float | None, Query(ge=0, description="Lowest value in euros")] = None,
    max_value: Annotated[float | None, Query(ge=0, description="Only values below this")] = None,
    closes_from: Annotated[date | None, Query(description="Deadline on this day or later")] = None,
    closes_until: Annotated[date | None, Query(description="Deadline on this day or earlier")] = None,
    company: Annotated[int | None, Query(description="Saved company to compare with")] = None,
    fitting: Annotated[bool, Query(description="Only tenders that can fit the company")] = False,
    hidden: Annotated[
        Literal["with", "without", "only"], Query(description="Tenders that a person has hidden")
    ] = "with",
    sort: Annotated[Literal["published", "deadline", "value", "fit"], Query()] = "published",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TenderList:
    """Search the saved tenders. Every filter that is given must fit."""
    if company is None and (fitting or sort == "fit"):
        raise HTTPException(status_code=422, detail="Choose a company to compare with.")
    try:
        compared = fits(db, company) if company is not None else {}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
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
        columns_fit = [f"LOWER(COALESCE({column}, '')) LIKE ? ESCAPE '\\'" for column in columns]
        columns_fit.append(
            "t.tender_id IN (SELECT tender_id FROM tender_codes WHERE LOWER(cig) LIKE ? ESCAPE '\\')"
        )
        where.append("(" + " OR ".join(columns_fit) + ")")
        params.extend([pattern] * len(columns_fit))
    if status:
        where.append("t.download_status = ?")
        params.append(status)
    if source:
        where.append("LOWER(t.source) = ?")
        params.append(source)
    clause = " WHERE " + " AND ".join(where) if where else ""
    latest, official, twice = latest_deadlines(db), details(db), repeated(db)
    put_away = hidden_ids(db)
    matches = db.execute(
        "SELECT t.tender_id, t.local_paths, t.raw_path, t.place_of_performance, t.cpv_codes FROM tenders t"
        + clause
        + " ORDER BY t.publication_date DESC, t.tender_id",
        params,
    ).fetchall()

    today = rome_now()[:10]
    found = []
    for tid, local_paths, raw_path, places, cpv_codes in matches:
        if (hidden == "without" and tid in put_away) or (hidden == "only" and tid not in put_away):
            continue
        if tid in twice or (with_documents and not buyer_files(parse_list(local_paths))):
            continue
        if added_since and (added_at(raw_path) or "") < added_since.isoformat():
            continue
        if fitting and compared.get(tid, {}).get("decision") not in FITTING:
            continue
        if region and not in_region(parse_list(places), region):
            continue
        if kind and contract_kind(parse_list(cpv_codes)) != kind:
            continue
        if min_value is not None or max_value is not None:
            value = official.get(tid, {}).get("estimated_value")
            if value is None or value < (min_value or 0) or (max_value is not None and value >= max_value):
                continue
        day, closing = closing_time(tid, raw_path, latest, official)
        if closes_from and closing[:10] < closes_from.isoformat():
            continue
        if closes_until and not (closing and closing[:10] <= closes_until.isoformat()):
            continue
        if open_only and closing and not is_open(closing):
            continue
        found.append((tid, day))
    if sort in ("deadline", "fit"):
        # Upcoming deadlines first, then unknown ones, then those already passed.
        found.sort(key=lambda item: (0 if item[1] >= today else 1 if not item[1] else 2, item[1]))
    if sort == "fit":
        # Equal scores keep the closest deadline first.
        found.sort(key=lambda item: fit_order(compared.get(item[0])))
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
        item.fit = Fit(**compared[item.tender_id]) if item.tender_id in compared else None
        item.hidden = item.tender_id in put_away
    total = len(found)
    return TenderList(items=items, total=total, limit=limit, offset=offset)


@router.get("/marks", response_model=dict[str, Progress], tags=["tenders"])
def list_marks(
    db: Database, ids: Annotated[str, Query(max_length=5000, description="Tender IDs with commas")]
) -> dict[str, dict[str, int]]:
    """Conflicts and checks of the tenders in a list. Those whose documents were not read are left out.

    This is apart from the list, because it can take a second and the list should not wait for it.
    """
    return marks(db, ids.split(",")[:100], details(db))


@router.put("/tenders/{tender_id}/hidden", status_code=204, tags=["tenders"])
def hide_tender(tender_id: str, db: Database) -> None:
    """Leave a tender out of the lists. Nothing is deleted."""
    if not hide(db, tender_id):
        raise HTTPException(status_code=404, detail="Unknown tender ID.")


@router.delete("/tenders/{tender_id}/hidden", status_code=204, tags=["tenders"])
def show_tender(tender_id: str, db: Database) -> None:
    show(db, tender_id)


@router.get("/tenders/{tender_id}/bid-check", response_model=BidCheck, tags=["bids"])
def check_bid(
    tender_id: str,
    db: Database,
    company: Annotated[int | None, Query(description="Saved company to compare with")] = None,
) -> dict[str, Any]:
    """List what a bid still needs and what does not fit together. A person must verify all of it."""
    official = details(db)
    try:
        found = findings(db, tender_id, official)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    facts = official.get(tender_id, {})
    try:
        checks = check_rules(db, company, tender_id, found, facts) if company is not None else None
    except LookupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    paths = parse_list(
        db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()[0]
    )
    files = buyer_files([path for path in paths if Path(path).suffix.lower() in SUPPORTED])
    read = {page[0] for page in found["pages"]}
    tender = dict(
        found=found,
        deadline_at=facts.get("deadline_at") or (latest_deadlines(db).get(tender_id) or [None])[-1],
        notice_url=facts.get("notice_url"),
        guarantee=facts.get("guarantee") or [],
        tasks=tasks.tasks(db, tender_id),
        documents=len(buyer_files(paths)),
        unread=sum(path not in read for path in files),
    )
    return readiness(tender, lambda answer: place_of(answer, found["labels"]), checks)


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
    put_away = hidden_ids(db)
    found = [row for row in missing.waiting(db) if row["tender_id"] not in put_away]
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
    company: Annotated[int | None, Query(description="Saved company to compare with")] = None,
) -> TenderDetail:
    """Return everything that the page of one tender shows."""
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
    summary.hidden = tender_id in hidden_ids(db)
    signals: list[dict[str, Any]] = []
    compared_rules: list[dict[str, Any]] = []
    if company is not None:
        try:
            if compared := fit(db, company, tender_id):
                signals = compared.pop("signals")
                summary.fit = Fit(**compared)
            compared_rules = check_rules(db, company, tender_id, found, facts)
        except LookupError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    checklist = tasks.tasks(db, tender_id) if bid else []
    return TenderDetail(
        **summary.model_dump(),
        bid=bid,
        tasks=checklist,
        fit_signals=signals,
        checks=compared_rules,
        suggested_tasks=tasks.suggestions(found["rules"], facts.get("guarantee"), checklist) if bid else [],
        reading=reading_now,
        reading_problems=problems,
        unread_documents=sum(path not in pages_by_path for path in buyer_files(readable)),
        eligibility=[clause for clause in clauses if not clause.kind.startswith("penalty")],
        penalties=[clause for clause in clauses if clause.kind.startswith("penalty")],
        facts=found["facts"],
        award=found["award"],
        lots=found["lots"],
        notice_lots=facts.get("lots") or [],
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
    """Answer a question with quotations from the documents of one tender."""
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
