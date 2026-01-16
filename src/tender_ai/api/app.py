"""HTTP API exposing saved notices, matching and cited document answers.

The API is a thin transport layer over the existing local engine and SQLite
database. It never invents evidence: matching responses keep the engine's
cited signals, and answers retain page citations or an explicit refusal.
Optional API-key protection applies whenever ``TENDER_API_KEY`` is set.
"""

import json
import logging
import os
import secrets
import sqlite3
from html import unescape
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated, Any, Iterator, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from tender_ai.ai.semantic import encoder
from tender_ai.api.models import (
    AskResponse,
    Clause,
    DocumentSummary,
    HealthResponse,
    MatchRequest,
    MatchResponse,
    QuestionRequest,
    TenderDetail,
    TenderList,
    TenderSummary,
)
from tender_ai.database.connection import database
from tender_ai.database.notices import buyer_files, details, is_open, latest_deadlines, repeated, rome_now
from tender_ai.document_processing.document_text import ERRORS
from tender_ai.extraction.requirements import cached_requirements, describe
from tender_ai.matching.engine import evaluate_database, read_notices, summarize
from tender_ai.matching.services import notice_deadlines, validate_profile
from tender_ai.rag.ask import answer_tender

logger = logging.getLogger(__name__)
API_VERSION = "0.1.0"
STATIC_DIR = Path(__file__).with_name("static")

TENDER_SELECT = """
    SELECT t.tender_id, t.title, t.buyer, t.publication_date, t.notice_type,
           t.cpv_codes, t.place_of_performance, t.download_status,
           t.local_paths, t.raw_path, {pages} AS indexed_pages, {chunks} AS indexed_chunks
    FROM tenders t
"""


def require_api_key(
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> None:
    """Reject requests with a missing or wrong key when one is configured."""
    expected = os.getenv("TENDER_API_KEY", "")
    if not expected:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
            headers={"WWW-Authenticate": "ApiKey"},
        )


def get_db() -> Iterator[sqlite3.Connection]:
    """Open one database connection per request, applying schema migrations."""
    with database(initialize=True, check_same_thread=False) as db:
        yield db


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


def ai_model_ready() -> bool:
    """Report whether the optional model files and runtime packages exist."""
    if any(find_spec(name) is None for name in ("numpy", "onnxruntime", "tokenizers")):
        return False
    from tender_ai.ai.setup_ai import FILES, FOLDER

    return all((FOLDER / Path(name).name).is_file() for name in FILES)


def _parse_list(value: Any) -> list[str]:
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


def _tables(db: sqlite3.Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _index_expressions(db: sqlite3.Connection) -> tuple[str, str]:
    tables = _tables(db)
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


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _deadlines(raw_path: str | None, tender_id: str) -> list[str]:
    if not raw_path:
        return []
    return notice_deadlines(read_notices(str(raw_path)).get(tender_id, {}))


def _summary_from_row(
    row: tuple[Any, ...], latest: dict[str, list[str]], official: dict[str, dict[str, Any]]
) -> TenderSummary:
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
    days = latest.get(tender_id) or _deadlines(raw_path, tender_id)
    facts = official.get(tender_id, {})
    return TenderSummary(
        tender_id=tender_id,
        title=unescape(title) if title else title,
        buyer=unescape(buyer) if buyer else buyer,
        publication_date=publication_date,
        notice_type=notice_type,
        cpv_codes=_parse_list(cpv_codes),
        place_of_performance=_parse_list(place_of_performance),
        download_status=download_status,
        deadline=days[-1] if days else None,
        deadline_at=facts.get("deadline_at"),
        deadline_changes=max(0, len(facts.get("history", [])) - 1),
        estimated_value=facts.get("estimated_value"),
        currency=facts.get("currency", "EUR"),
        document_count=len(buyer_files(_parse_list(local_paths))),
        indexed_pages=indexed_pages,
        indexed_chunks=indexed_chunks,
    )


def _cors_origins() -> list[str]:
    return [origin.strip() for origin in os.getenv("TENDER_CORS_ORIGINS", "").split(",") if origin.strip()]


def create_app() -> FastAPI:
    """Create the FastAPI application and register routes."""
    app = FastAPI(
        title="Tender AI API",
        version=API_VERSION,
        description=(
            "Inspect saved Italian public-tender notices, screen them against a company "
            "profile and ask cited questions about downloaded bidding documents."
        ),
    )
    origins = _cors_origins()
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-API-Key"],
        )

    @app.exception_handler(sqlite3.Error)
    async def handle_database_error(_request: Request, exc: sqlite3.Error) -> JSONResponse:
        logger.error("API database error: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "Database unavailable."})

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {
            "name": "Tender AI API",
            "version": API_VERSION,
            "ui": "/ui",
            "health": "/health",
            "docs": "/docs",
        }

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health(db: Annotated[sqlite3.Connection, Depends(get_db)]) -> HealthResponse:
        hidden = repeated(db)
        tenders = db.execute("SELECT COUNT(*) FROM tenders").fetchone()[0] - len(hidden)
        indexed = 0
        if "document_pages" in _tables(db):
            rows = db.execute("SELECT DISTINCT tender_id FROM document_pages")
            indexed = len({row[0] for row in rows} - hidden)
        return HealthResponse(
            status="ok",
            database="ok",
            tenders=tenders,
            indexed_tenders=indexed,
            ai_available=ai_model_ready(),
            version=API_VERSION,
        )

    protected = APIRouter(dependencies=[Depends(require_api_key)])

    @protected.get("/tenders", response_model=TenderList, tags=["tenders"])
    def list_tenders(
        db: Annotated[sqlite3.Connection, Depends(get_db)],
        q: Annotated[str | None, Query(max_length=200, description="Search text")] = None,
        status: Annotated[str | None, Query(max_length=64, description="Download status")] = None,
        open_only: Annotated[bool, Query(description="Hide tenders whose deadline has passed")] = False,
        with_documents: Annotated[bool, Query(description="Only tenders with buyer documents")] = False,
        sort: Annotated[Literal["published", "deadline", "value"], Query()] = "published",
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> TenderList:
        pages, chunks = _index_expressions(db)
        where: list[str] = []
        params: list[Any] = []
        if q and q.strip():
            pattern = f"%{_escape_like(q.strip().casefold())}%"
            columns = (
                "t.tender_id",
                "t.title",
                "t.buyer",
                "t.cpv_codes",
                "t.place_of_performance",
            )
            where.append(
                "("
                + " OR ".join(f"LOWER(COALESCE({column}, '')) LIKE ? ESCAPE '\\'" for column in columns)
                + ")"
            )
            params.extend([pattern] * len(columns))
        if status:
            where.append("t.download_status = ?")
            params.append(status)
        clause = " WHERE " + " AND ".join(where) if where else ""
        latest, official, hidden = latest_deadlines(db), details(db), repeated(db)
        matches = db.execute(
            "SELECT t.tender_id, t.local_paths, t.raw_path FROM tenders t"
            + clause
            + " ORDER BY t.publication_date DESC, t.tender_id",
            params,
        ).fetchall()

        def last_day(tid: str, raw_path: str | None) -> str:
            return (latest.get(tid) or _deadlines(raw_path, tid) or [""])[-1]

        today = rome_now()[:10]
        found = []
        for tid, local_paths, raw_path in matches:
            if tid in hidden or (with_documents and not buyer_files(_parse_list(local_paths))):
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
        items = [_summary_from_row(by_id[tid], latest, official) for tid in shown]
        total = len(found)
        return TenderList(items=items, total=total, limit=limit, offset=offset)

    @protected.get("/tenders/{tender_id}", response_model=TenderDetail, tags=["tenders"])
    def get_tender(
        tender_id: str,
        db: Annotated[sqlite3.Connection, Depends(get_db)],
    ) -> TenderDetail:
        pages, chunks = _index_expressions(db)
        row = db.execute(
            TENDER_SELECT.format(pages=pages, chunks=chunks) + " WHERE t.tender_id = ?",
            (tender_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Unknown tender ID.")
        latest, official = latest_deadlines(db), details(db)
        summary = _summary_from_row(row, latest, official)
        facts = official.get(tender_id, {})
        tables = _tables(db)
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
        documents = []
        for path in _parse_list(row[8]):
            file_path = Path(path)
            documents.append(
                DocumentSummary(
                    name=file_path.name,
                    type=file_path.suffix.lstrip(".").lower() or "file",
                    pages=pages_by_path.get(path, 0),
                    chunks=chunks_by_path.get(path, 0),
                )
            )
        saved = []
        if "document_pages" in tables:
            saved = db.execute(
                "SELECT path, page, text FROM document_pages WHERE tender_id = ? ORDER BY path, page",
                (tender_id,),
            ).fetchall()
        clauses = [
            Clause(
                kind=item["kind"],
                title=item["title"],
                detail=describe(item),
                source=Path(item["source"]).name,
                page=item["page"],
                excerpt=item["excerpt"],
            )
            for item in cached_requirements(saved)
        ]
        return TenderDetail(
            **summary.model_dump(),
            eligibility=[clause for clause in clauses if not clause.kind.startswith("penalty")],
            penalties=[clause for clause in clauses if clause.kind.startswith("penalty")],
            deadlines=latest.get(tender_id) or _deadlines(row[9], tender_id),
            documents=documents,
            **{
                key: facts[key]
                for key in ("history", "durations", "description", "requirements", "guarantee", "buyer_pages")
                if key in facts
            },
        )

    @protected.post("/match", response_model=MatchResponse, tags=["matching"])
    def match_tenders(
        request: MatchRequest,
        db: Annotated[sqlite3.Connection, Depends(get_db)],
    ) -> MatchResponse:
        try:
            validate_profile(request.profile)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if request.tender_id:
            exists = db.execute("SELECT 1 FROM tenders WHERE tender_id = ?", (request.tender_id,)).fetchone()
            if not exists:
                raise HTTPException(status_code=404, detail="Unknown tender ID.")
        results = evaluate_database(
            db,
            request.profile,
            tender_id=request.tender_id,
            today=request.today,
        )
        shown = (
            results
            if request.include_all
            else [item for item in results if item["decision"] in {"shortlist", "review"}]
        )
        if request.limit:
            shown = shown[: request.limit]
        return MatchResponse(
            profile=request.profile["name"],
            evaluated=len(results),
            shown=len(shown),
            summary=summarize(results),
            results=shown,
        )

    @protected.post(
        "/tenders/{tender_id}/questions",
        response_model=AskResponse,
        tags=["questions"],
    )
    def ask_question(
        tender_id: str,
        request: QuestionRequest,
        db: Annotated[sqlite3.Connection, Depends(get_db)],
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

    app.include_router(protected)
    if STATIC_DIR.is_dir():
        app.mount("/ui", StaticFiles(directory=STATIC_DIR, html=True), name="ui")
    return app


app = create_app()
