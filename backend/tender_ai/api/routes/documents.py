"""Add, remove and read the documents of a tender, and show their pages."""

import logging
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi import Path as PathNumber
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from tender_ai.api.common import Database, Person, parse_list, require_type, saved_pdf, table_names
from tender_ai.api.models import PageView, UploadResponse
from tender_ai.collector.by_hand import FORMATS, import_documents, remove_document
from tender_ai.collector.file_choice import clean_name, readable_name
from tender_ai.database.connection import database
from tender_ai.documents.page_view import page_image, quote_marks
from tender_ai.services import activity, reading

router = APIRouter()
logger = logging.getLogger(__name__)
MAX_UPLOAD = 100_000_000


def note_files(tender_id: str, person: str, action: str, names: list[str]) -> None:
    """Add a change of files to the history. The files are safe already, so a busy database is no error."""
    try:
        with database() as db:
            activity.record(db, tender_id, person, action, ", ".join(names))
    except sqlite3.OperationalError as exc:
        logger.warning("The history of %s misses an entry: %s", tender_id, exc)


def explain_note(note: str) -> str:
    """Tell a person why a file was left out, and what to do about it."""
    if note.startswith("Needs review: ") and note.endswith("Document purpose unclear"):
        name = note.removeprefix("Needs review: ").rsplit(": ", 1)[0]
        return (
            f"{name} was left out because its name does not say what it is. Add it on its own if you need it."
        )
    if note.endswith("not a complete PDF"):
        name = note.removeprefix("Skipped ").rsplit(": ", 1)[0]
        return f"{name} is not a complete PDF. The website may have sent an error page instead."
    return note.removeprefix("Skipped ").removeprefix("Needs review: ")


@router.post(
    "/tenders/{tender_id}/documents",
    response_model=UploadResponse,
    status_code=201,
    tags=["documents"],
    dependencies=[Depends(require_type("application/octet-stream"))],
)
async def add_document(
    tender_id: str,
    request: Request,
    name: Annotated[str, Query(min_length=1, max_length=300, description="Original file name")],
    person: Person,
) -> UploadResponse:
    """Save one file sent as the request body, then read it in the background."""
    name = clean_name(name)
    if Path(name).suffix.lower() not in FORMATS | {".zip"}:
        raise HTTPException(status_code=422, detail=f"{name}: this kind of file is not supported.")
    notes: list[str] = []
    with TemporaryDirectory() as folder:
        source, size = Path(folder) / name, 0
        with source.open("wb") as target:
            async for block in request.stream():
                size += len(block)
                if size > MAX_UPLOAD:
                    raise HTTPException(status_code=413, detail=f"{name} is larger than 100 MB.")
                target.write(block)
        if not size:
            raise HTTPException(status_code=422, detail=f"{name} is empty.")
        try:
            saved = await run_in_threadpool(import_documents, tender_id, [source], notes.append)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Unknown tender ID.") from exc
    skipped = [explain_note(note) for note in notes if not note.startswith("Extracted ")]
    if not saved:
        raise HTTPException(status_code=422, detail="; ".join(skipped) or f"Nothing to save in {name}.")
    names = [readable_name(path) for path in saved]
    await run_in_threadpool(note_files, tender_id, person, "Added documents", names)
    reading.reader.start(tender_id)
    return UploadResponse(saved=names, notes=skipped)


@router.post(
    "/tenders/{tender_id}/documents/read",
    status_code=202,
    tags=["documents"],
    dependencies=[Depends(require_type("application/json"))],
)
def read_documents(tender_id: str, db: Database) -> dict[str, bool]:
    """Read saved documents that have no stored text yet."""
    if not db.execute("SELECT 1 FROM tenders WHERE tender_id = ?", (tender_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Unknown tender ID.")
    if not reading.reader.state(tender_id)[0]:
        reading.reader.start(tender_id)
    return {"reading": True}


@router.delete("/tenders/{tender_id}/documents/{name}", status_code=204, tags=["documents"])
def delete_document(tender_id: str, name: str, person: Person) -> None:
    """Remove a file that a person added. Collected files cannot be removed."""
    if not remove_document(tender_id, name):
        raise HTTPException(status_code=404, detail="No file with this name was added by hand.")
    note_files(tender_id, person, "Removed a document", [readable_name(name)])


@router.get("/tenders/{tender_id}/documents/{name}/pages/{page}", tags=["documents"])
def show_page(
    tender_id: str, name: str, page: Annotated[int, PathNumber(ge=1, le=5000)], db: Database
) -> Response:
    """Show one page of a PDF as a picture."""
    try:
        picture = page_image(saved_pdf(db, tender_id, name), page)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(picture, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get(
    "/tenders/{tender_id}/documents/{name}/pages/{page}/view", response_model=PageView, tags=["documents"]
)
def view_page(
    tender_id: str,
    name: str,
    page: Annotated[int, PathNumber(ge=1, le=5000)],
    db: Database,
    quote: Annotated[str, Query(max_length=3000, description="Text to mark on the page")] = "",
) -> PageView:
    """Return the saved text of a page, and where a quotation stands on its picture."""
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()
    path = next((path for path in parse_list(row[0]) if Path(path).name == name), None) if row else None
    if not path:
        raise HTTPException(status_code=404, detail="This document is not saved.")
    text = None
    if "document_pages" in table_names(db):
        text = db.execute(
            "SELECT text FROM document_pages WHERE tender_id=? AND path=? AND page=?",
            (tender_id, path, page),
        ).fetchone()
    is_pdf = Path(path).suffix.lower() == ".pdf" and Path(path).is_file()
    return PageView(
        label=readable_name(path),
        image=is_pdf,
        text=text[0] if text else "",
        marks=quote_marks(path, page, quote) if is_pdf and quote else [],
    )
