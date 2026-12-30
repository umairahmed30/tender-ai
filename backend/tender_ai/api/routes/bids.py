"""The tenders a person follows."""

from contextlib import contextmanager
from datetime import date, timedelta
from html import unescape
from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException

from tender_ai.api.common import (
    TENDER_SELECT,
    Database,
    Person,
    index_expressions,
    require_type,
    summary_from_row,
)
from tender_ai.api.models import BidItem, BidRequest, OpenTask, Reminder, TaskChange, TasksRequest
from tender_ai.database.notices import details, latest_deadlines, rome_now
from tender_ai.services import activity, bids, reminders, tasks
from tender_ai.services.findings import findings, progress

router = APIRouter()
# A task that is due in this many days is marked.
SOON = 3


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
    latest, official, lists = latest_deadlines(db), details(db), tasks.summaries(db)
    items = []
    for row in rows:
        summary = summary_from_row(row, latest, official)
        summary.bid_status = found[row[0]]["status"]
        items.append(
            BidItem(
                **summary.model_dump(),
                bid=found[row[0]],
                tasks=lists.get(row[0]),
                progress=progress(findings(db, row[0], official)),
            )
        )
    return sorted(items, key=lambda item: item.deadline_at or item.deadline or "9999")


@router.get("/tasks", response_model=list[OpenTask], tags=["bids"])
def list_tasks(db: Database) -> list[OpenTask]:
    """List the open tasks of all running bids, with those that need attention marked."""
    official, latest, found = details(db), latest_deadlines(db), []
    today = rome_now()[:10]
    soon = (date.fromisoformat(today) + timedelta(days=SOON)).isoformat()
    for task in tasks.open_tasks(db):
        tender_id = task["tender_id"]
        title, buyer = db.execute(
            "SELECT title, buyer FROM tenders WHERE tender_id=?", (tender_id,)
        ).fetchone() or ("", "")
        deadline = official.get(tender_id, {}).get("deadline_at") or (latest.get(tender_id) or [None])[-1]
        due, alert = task["due"], None
        if due:
            late_plan = deadline and due > deadline[:10]
            alert = (
                "late" if due < today else "after_deadline" if late_plan else "soon" if due <= soon else None
            )
        found.append(
            OpenTask(
                **task,
                tender_title=unescape(title or ""),
                buyer=unescape(buyer or ""),
                deadline=deadline,
                alert=alert,
            )
        )
    return found


@router.get("/reminders", response_model=list[Reminder], tags=["bids"])
def list_reminders(db: Database) -> list[Reminder]:
    """List the bids that are still to be sent, 7, 3 and 1 days before their deadline."""
    lists, found = tasks.summaries(db), []
    for item in reminders.reminders(db):
        title, buyer = db.execute(
            "SELECT title, buyer FROM tenders WHERE tender_id=?", (item["tender_id"],)
        ).fetchone() or ("", "")
        found.append(
            Reminder(
                **item,
                title=unescape(title or ""),
                buyer=unescape(buyer or ""),
                tasks=lists.get(item["tender_id"]),
            )
        )
    return found


@router.delete("/reminders/{tender_id}", status_code=204, tags=["bids"])
def put_reminder_away(tender_id: str, db: Database) -> None:
    """Put the current reminder away. The next one still comes."""
    if not reminders.put_away(db, tender_id):
        raise HTTPException(status_code=404, detail="There is no reminder for this tender.")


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
    tasks.remove_all(db, tender_id)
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


@router.post(
    "/bids/{tender_id}/tasks",
    status_code=204,
    tags=["bids"],
    dependencies=[Depends(require_type("application/json"))],
)
def add_tasks(tender_id: str, request: TasksRequest, db: Database, person: Person) -> None:
    """Add tasks to the checklist of a tender you follow."""
    with task_errors():
        tasks.add(db, tender_id, [item.model_dump() for item in request.tasks])
    detail = request.tasks[0].title if len(request.tasks) == 1 else f"{len(request.tasks)} tasks"
    activity.record(db, tender_id, person, "Added to the checklist", detail)


@router.put("/bids/{tender_id}/tasks/{number}", status_code=204, tags=["bids"])
def change_task(tender_id: str, number: int, request: TaskChange, db: Database, person: Person) -> None:
    """Tick a task, or change its text, person or date."""
    with task_errors():
        old = tasks.change(db, tender_id, number, request.model_dump(exclude_unset=True), person)
    done = request.status == "done" if request.status else request.done
    if done is not None and done != bool(old["done_at"]):
        action = "Finished a task" if done else "Opened a task again"
        activity.record(db, tender_id, person, action, old["title"])


@router.delete("/bids/{tender_id}/tasks/{number}", status_code=204, tags=["bids"])
def remove_task(tender_id: str, number: int, db: Database, person: Person) -> None:
    old = tasks.remove(db, tender_id, number)
    if not old:
        raise HTTPException(status_code=404, detail="This task is no longer on the checklist.")
    activity.record(db, tender_id, person, "Removed a task", old["title"])


@contextmanager
def task_errors() -> Iterator[None]:
    """Turn the errors of the checklist into answers that the web app can show."""
    try:
        yield
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
