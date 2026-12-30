"""The daily update and what it brought."""

from datetime import date, datetime, timedelta
from html import unescape
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from tender_ai.api.common import Database, require_type
from tender_ai.api.models import MovedDeadline, Unread, Updates
from tender_ai.database.notices import added_at, details, is_open, repeated, rome_now
from tender_ai.services import alerts, bids, reminders, runs, tasks
from tender_ai.services.hidden import hidden

router = APIRouter()


@router.get("/updates", response_model=Updates, tags=["updates"])
def updates(
    db: Database,
    days: Annotated[int, Query(ge=1, le=30, description="Today counts as the first day")] = 7,
) -> Updates:
    """Return what the latest updates brought, for the page What's new."""
    today = datetime.strptime(rome_now()[:10], "%Y-%m-%d")
    since = (today - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    official, left_out = details(db), repeated(db) | hidden(db)
    added, moved = 0, []
    for tid, title, buyer, raw_path in db.execute("SELECT tender_id, title, buyer, raw_path FROM tenders"):
        facts = official.get(tid, {})
        closing = facts.get("deadline_at")
        if tid in left_out or (closing and not is_open(closing)):
            continue
        added += (added_at(raw_path) or "") >= since
        steps = facts.get("history", [])
        if len(steps) > 1 and steps[-1]["published"] >= since:
            moved.append(
                MovedDeadline(
                    tender_id=tid,
                    title=unescape(title or ""),
                    buyer=unescape(buyer or ""),
                    before=steps[-2]["deadline"],
                    after=steps[-1]["deadline"],
                    published=steps[-1]["published"],
                )
            )
    moved.sort(key=lambda item: item.after)
    moved.sort(key=lambda item: item.published, reverse=True)
    running, step = runs.running(), runs.progress()
    return Updates(
        since=since,
        running=running,
        progress=step if running else None,
        stopped=None if running else step,
        last_run=runs.last(db),
        added=added,
        moved=moved,
    )


@router.get("/unread", response_model=Unread, tags=["system"])
def count_unread(db: Database) -> dict[str, int | bool]:
    """Count what the menu shows as new."""
    yesterday = (date.fromisoformat(rome_now()[:10]) - timedelta(days=1)).isoformat()
    return dict(
        companies=sum(item["unread"] for item in alerts.companies(db)),
        bids=bids.unread(db),
        reminders=len(reminders.reminders(db)),
        late_tasks=tasks.due_soon(db, yesterday),
        running=runs.running(),
    )


@router.post(
    "/updates/run",
    status_code=202,
    tags=["updates"],
    dependencies=[Depends(require_type("application/json"))],
)
def run_update() -> dict[str, bool]:
    """Start the daily update now, unless one is already running."""
    return {"started": runs.start()}


@router.post(
    "/updates/stop",
    tags=["updates"],
    dependencies=[Depends(require_type("application/json"))],
)
def stop_update() -> dict[str, bool]:
    """End the running update. What it finished stays saved."""
    return {"stopped": runs.stop()}
