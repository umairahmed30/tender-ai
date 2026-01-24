"""Saved companies, the tenders that fit them, and their news."""

import json
import sqlite3
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from tender_ai.api.common import Database, contract_kind, parse_list, require_type
from tender_ai.api.models import (
    Company,
    CompanyAlerts,
    CompanyRequest,
    MatchRequest,
    MatchResponse,
    SeenRequest,
)
from tender_ai.database.notices import added_at, buyer_files, details, rome_now
from tender_ai.matching.engine import DECISION_ORDER, evaluate_database, summarize
from tender_ai.matching.requirement_checks import compare_with_tender, count
from tender_ai.matching.services import validate_profile
from tender_ai.services import alerts, bids
from tender_ai.services.hidden import hidden

router = APIRouter()
CATALOGUE = Path(__file__).parents[1] / "catalogue.json"


@router.get("/catalogue", tags=["matching"])
def catalogue() -> dict:
    """List the kinds of work, regions and certificates offered in the company form."""
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


@router.post("/match", response_model=MatchResponse, tags=["matching"])
def match_tenders(
    request: MatchRequest,
    db: Database,
) -> MatchResponse:
    """Compare every saved tender with a company profile, without saving the company."""
    try:
        validate_profile(request.profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if request.tender_id:
        exists = db.execute("SELECT 1 FROM tenders WHERE tender_id = ?", (request.tender_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Unknown tender ID.")
    wanted = set(DECISION_ORDER) if request.include_all else {"shortlist", "review"}
    if request.decisions is not None:
        wanted = set(request.decisions)
    results = evaluate_database(
        db,
        request.profile,
        tender_id=request.tender_id,
        today=request.today,
        read_rejected="reject" in wanted,
        with_rules=True,
    )
    if not request.tender_id:
        put_away = hidden(db)
        results = [item for item in results if item["tender_id"] not in put_away]
    shown = [item for item in results if item["decision"] in wanted]
    if request.limit:
        shown = shown[: request.limit]
    official = details(db)
    rows = db.execute("SELECT tender_id, raw_path, cpv_codes FROM tenders").fetchall()
    saved_at = {tid: added_at(path) for tid, path, _ in rows}
    kinds = {tid: contract_kind(parse_list(codes)) for tid, _, codes in rows}
    following = bids.statuses(db)
    today = str(request.today or rome_now()[:10])
    for item in shown:
        item["bid_status"] = following.get(item["tender_id"])
        facts = official.get(item["tender_id"], {})
        item["kind"] = kinds.get(item["tender_id"])
        item["added_at"] = saved_at.get(item["tender_id"])
        item.update({key: facts.get(key) for key in ("deadline_at", "estimated_value", "currency")})
        checks = compare_with_tender(item, facts, request.profile, today)
        item["rule_counts"] = count(checks)
        # With their sources these are long, so a list of tenders only gets the counts.
        item["checks"] = checks if request.tender_id else []
    return MatchResponse(
        profile=request.profile["name"],
        evaluated=len(results),
        shown=len(shown),
        summary=summarize(results),
        results=shown,
    )


@router.get("/companies", response_model=list[Company], tags=["companies"])
def list_companies(db: Database) -> list[dict[str, Any]]:
    return alerts.companies(db)


def save_company(db: sqlite3.Connection, profile: dict[str, Any], number: int | None = None) -> Company:
    """Save a company and return it as the list shows it."""
    try:
        number = alerts.save_company(db, profile, number)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return next(Company(**item) for item in alerts.companies(db) if item["id"] == number)


@router.post(
    "/companies",
    status_code=201,
    response_model=Company,
    tags=["companies"],
    dependencies=[Depends(require_type("application/json"))],
)
def add_company(request: CompanyRequest, db: Database) -> Company:
    """Save a company. Later updates then report what is new for it."""
    return save_company(db, request.profile)


@router.put("/companies/{number}", response_model=Company, tags=["companies"])
def change_company(number: int, request: CompanyRequest, db: Database) -> Company:
    return save_company(db, request.profile, number)


@router.delete("/companies/{number}", status_code=204, tags=["companies"])
def remove_company(number: int, db: Database) -> None:
    if not alerts.delete_company(db, number):
        raise HTTPException(status_code=404, detail="This company is no longer saved.")


@router.post(
    "/companies/{number}/seen",
    status_code=204,
    tags=["companies"],
    dependencies=[Depends(require_type("application/json"))],
)
def mark_seen(number: int, request: SeenRequest, db: Database) -> None:
    alerts.mark_seen(db, number, request.until)


@router.get("/alerts", response_model=list[CompanyAlerts], tags=["companies"])
def list_alerts(
    db: Database,
    days: Annotated[int, Query(ge=1, le=30, description="Also show changes read in this period")] = 7,
) -> list[dict[str, Any]]:
    """Show, for every company, the tenders with changes that are unread or recent."""
    today = datetime.strptime(rome_now()[:10], "%Y-%m-%d")
    since = (today - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    official, following, found = details(db), bids.statuses(db), []
    for company in alerts.companies(db):
        items = alerts.alerts(db, company["id"], since)
        for item in items:
            title, buyer, paths = db.execute(
                "SELECT title, buyer, local_paths FROM tenders WHERE tender_id=?", (item["tender_id"],)
            ).fetchone()
            facts = official.get(item["tender_id"], {})
            item.update(
                title=unescape(title or ""),
                buyer=unescape(buyer or ""),
                document_count=len(buyer_files(parse_list(paths))),
                bid_status=following.get(item["tender_id"]),
                estimated_value=facts.get("estimated_value"),
                currency=facts.get("currency"),
            )
        found.append(dict(id=company["id"], name=company["name"], alerts=items))
    return found
