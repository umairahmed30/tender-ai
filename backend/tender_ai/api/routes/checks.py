"""What a person decided about a rule or fact."""

from fastapi import APIRouter, HTTPException

from tender_ai.api.common import Database, Person
from tender_ai.api.models import CheckRequest
from tender_ai.services import checks
from tender_ai.services.findings import CONFLICTS, find, findings

router = APIRouter()


@router.put("/tenders/{tender_id}/checks/{key}", status_code=204, tags=["checks"])
def save_check(tender_id: str, key: str, request: CheckRequest, db: Database, person: Person) -> None:
    """Save what a person decided about a rule or fact, after reading the document."""
    try:
        item = find(findings(db, tender_id), key)
        if not item:
            raise LookupError("The documents changed, so this rule is gone. Reload the page.")
        if request.result == "settled" and item.get("state") not in CONFLICTS:
            raise ValueError("The documents and the notice agree here, so there is nothing to settle.")
        checks.save_check(db, tender_id, key, item, request.result, request.note, person)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/tenders/{tender_id}/checks/{key}", status_code=204, tags=["checks"])
def remove_check(tender_id: str, key: str, db: Database, person: Person) -> None:
    """Take a decision back."""
    if not checks.remove_check(db, tender_id, key, person):
        raise HTTPException(status_code=404, detail="This rule was not checked.")
