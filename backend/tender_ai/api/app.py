"""HTTP API exposing saved notices, matching and cited document answers.

The API is a thin transport layer over the existing local engine and SQLite
database. It never invents evidence: matching responses keep the engine's
cited signals, and answers retain page citations or an explicit refusal.
Optional API-key protection applies whenever ``TENDER_API_KEY`` is set.
"""

import logging
import os
import secrets
import sqlite3
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from tender_ai.api.common import Database, table_names
from tender_ai.api.models import HealthResponse
from tender_ai.api.routes import (
    bids,
    checks,
    companies,
    documents,
    labels,
    market,
    searches,
    tenders,
    today,
    updates,
)
from tender_ai.database.notices import repeated

logger = logging.getLogger(__name__)
API_VERSION = "0.1.0"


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


def ai_model_ready() -> bool:
    """Report whether the optional model files and runtime packages exist."""
    if any(find_spec(name) is None for name in ("numpy", "onnxruntime", "tokenizers")):
        return False
    from tender_ai.ai.setup_ai import FILES, FOLDER

    return all((FOLDER / Path(name).name).is_file() for name in FILES)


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
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Content-Type", "X-API-Key", "X-Person"],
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
            "health": "/health",
            "docs": "/docs",
        }

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health(db: Database) -> HealthResponse:
        hidden = repeated(db)
        total = db.execute("SELECT COUNT(*) FROM tenders").fetchone()[0] - len(hidden)
        indexed = 0
        if "document_pages" in table_names(db):
            rows = db.execute("SELECT DISTINCT tender_id FROM document_pages")
            indexed = len({row[0] for row in rows} - hidden)
        return HealthResponse(
            status="ok",
            database="ok",
            tenders=total,
            indexed_tenders=indexed,
            ai_available=ai_model_ready(),
            version=API_VERSION,
        )

    for part in (tenders, searches, documents, checks, bids, companies, market, today, updates, labels):
        app.include_router(part.router, dependencies=[Depends(require_api_key)])
    return app


app = create_app()
