"""Searches of the tender list that a person keeps."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from tender_ai.api.common import Database, require_type
from tender_ai.api.models import Search, SearchRequest
from tender_ai.services import searches

router = APIRouter()


@router.get("/searches", response_model=list[Search], tags=["tenders"])
def list_searches(db: Database) -> list[dict[str, Any]]:
    return searches.searches(db)


@router.post(
    "/searches",
    status_code=204,
    tags=["tenders"],
    dependencies=[Depends(require_type("application/json"))],
)
def save_search(request: SearchRequest, db: Database) -> None:
    try:
        searches.save(db, request.name, request.query)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/searches/{number}", status_code=204, tags=["tenders"])
def delete_search(number: int, db: Database) -> None:
    if not searches.delete(db, number):
        raise HTTPException(status_code=404, detail="This search is no longer saved.")
