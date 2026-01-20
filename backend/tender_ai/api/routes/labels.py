"""Checking the answer key of the benchmarks by hand."""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query

from tender_ai.api.common import Database, saved_pdf
from tender_ai.api.models import LabelAnswer, LabelQuestion, LabelSet, Mark
from tender_ai.evaluation import label_check

router = APIRouter()


@router.get("/labels", response_model=list[LabelSet], tags=["labels"])
def list_labels() -> list[dict[str, Any]]:
    """Show how many benchmark labels a person has checked."""
    return label_check.overview()


@router.get("/labels/{name}/{tender_id}/{field}", response_model=LabelQuestion, tags=["labels"])
def get_label(name: str, tender_id: str, field: str, db: Database) -> dict[str, Any]:
    try:
        return label_check.question(db, name, tender_id, field)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/labels/{name}/{tender_id}/{field}", status_code=204, tags=["labels"])
def answer_label(name: str, tender_id: str, field: str, request: LabelAnswer) -> None:
    """Save the answer in the label file."""
    try:
        label_check.answer(name, tender_id, field, request.result, request.value, request.page)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/labels/{name}/{tender_id}/{field}/marks", response_model=list[Mark], tags=["labels"])
def mark_page(
    name: str,
    tender_id: str,
    field: str,
    db: Database,
    document: Annotated[str, Query(max_length=300)],
    page: Annotated[int, Query(ge=1, le=5000)],
) -> list[dict[str, Any]]:
    """Find the value and the related words on a page."""
    try:
        label = label_check.label(name, tender_id, field)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return label_check.marks(saved_pdf(db, tender_id, document), page, field, label)
