"""The tenders a person follows."""

from fastapi import APIRouter, Depends, HTTPException

from tender_ai.api.common import (
    TENDER_SELECT,
    Database,
    Person,
    index_expressions,
    require_type,
    summary_from_row,
)
from tender_ai.api.models import BidItem, BidRequest
from tender_ai.database.notices import details, latest_deadlines
from tender_ai.services import activity, bids
from tender_ai.services.findings import findings, progress

router = APIRouter()


@router.get("/bids", response_model=list[BidItem], tags=["bids"])
def list_bids(db: Database) -> list[BidItem]:
    """List the tenders you follow, closest deadline first."""
    found = bids.tracked(db)
    if not found:
        return []
    pages, chunks = index_expressions(db)
    rows = db.execute(
        TENDER_SELECT.format(pages=pages, chunks=chunks)
        + f" WHERE t.tender_id IN ({','.join('?' * len(found))})",
        list(found),
    ).fetchall()
    latest, official = latest_deadlines(db), details(db)
    items = []
    for row in rows:
        summary = summary_from_row(row, latest, official)
        summary.bid_status = found[row[0]]["status"]
        items.append(
            BidItem(
                **summary.model_dump(),
                bid=found[row[0]],
                progress=progress(findings(db, row[0], official)),
            )
        )
    return sorted(items, key=lambda item: item.deadline_at or item.deadline or "9999")


@router.put("/bids/{tender_id}", status_code=204, tags=["bids"])
def save_bid(tender_id: str, request: BidRequest, db: Database, person: Person) -> None:
    """Follow a tender, or change its status or notes."""
    old = bids.tracked(db).get(tender_id)
    try:
        bids.save_bid(db, tender_id, request.status, request.notes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not old:
        activity.record(db, tender_id, person, "Started following")
    if request.status and request.status != (old["status"] if old else bids.OPEN[0]):
        activity.record(db, tender_id, person, "Changed the status", request.status.capitalize())
    if request.notes is not None and request.notes != (old["notes"] if old else ""):
        activity.record(db, tender_id, person, "Changed the notes")


@router.delete("/bids/{tender_id}", status_code=204, tags=["bids"])
def remove_bid(tender_id: str, db: Database, person: Person) -> None:
    if not bids.remove_bid(db, tender_id):
        raise HTTPException(status_code=404, detail="You are not following this tender.")
    activity.record(db, tender_id, person, "Stopped following")


@router.post(
    "/bids/{tender_id}/seen",
    status_code=204,
    tags=["bids"],
    dependencies=[Depends(require_type("application/json"))],
)
def confirm_bid(tender_id: str, db: Database, person: Person) -> None:
    """Confirm the moved deadline and the new documents."""
    old = bids.tracked(db).get(tender_id)
    if not bids.confirm(db, tender_id):
        raise HTTPException(status_code=404, detail="You are not following this tender.")
    if old and (old["moved_from"] or old["new_documents"]):
        activity.record(db, tender_id, person, "Confirmed the changes")
