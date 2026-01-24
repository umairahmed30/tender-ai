"""The home page: what is open now and what closes soon."""

from datetime import date, timedelta

from fastapi import APIRouter

from tender_ai.api.common import Database, closing_time, contract_kind, parse_list
from tender_ai.api.models import ClosingDay, Today
from tender_ai.database.notices import added_at, details, is_open, latest_deadlines, repeated, rome_now
from tender_ai.services import tasks
from tender_ai.services.hidden import hidden

router = APIRouter()
DAYS, WEEK = 14, 7


@router.get("/today", response_model=Today, tags=["updates"])
def today(db: Database) -> Today:
    """Count what the home page shows: open tenders, near deadlines and due tasks."""
    first = date.fromisoformat(rome_now()[:10])
    days = {
        day: ClosingDay(day=day) for day in ((first + timedelta(days=n)).isoformat() for n in range(DAYS))
    }
    yesterday = (first - timedelta(days=1)).isoformat()
    week_end = (first + timedelta(days=WEEK)).isoformat()
    latest, official, left_out = latest_deadlines(db), details(db), repeated(db) | hidden(db)
    total = added = week = 0
    for tender_id, raw_path, cpv_codes in db.execute("SELECT tender_id, raw_path, cpv_codes FROM tenders"):
        closing = closing_time(tender_id, raw_path, latest, official)[1]
        if tender_id in left_out or (closing and not is_open(closing)):
            continue
        total += 1
        added += (added_at(raw_path) or "") >= yesterday
        week += bool(closing) and closing[:10] <= week_end
        if found := days.get(closing[:10]):
            found.total += 1
            if kind := contract_kind(parse_list(cpv_codes)):
                setattr(found, kind, getattr(found, kind) + 1)
    return Today(
        open=total, added=added, week=week, tasks=tasks.due_soon(db, week_end), days=list(days.values())
    )
