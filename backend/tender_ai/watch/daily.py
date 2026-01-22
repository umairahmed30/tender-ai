"""Run a bounded scout and reviewer against public TED notices."""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import requests

from tender_ai.core.config import TED_SEARCH_URL
from tender_ai.ted.fetch_notices import pick_text
from tender_ai.watch import ledger
from tender_ai.watch.activity import summarize
from tender_ai.watch.models import BACKENDS, choose_action

QUERY = "buyer-country = ITA AND notice-type = cn-standard SORT BY publication-number DESC"
DATES = "deadline-receipt-tender-date-lot"


def search():
    response = requests.post(
        TED_SEARCH_URL,
        json={
            "query": QUERY,
            "fields": ["publication-number", "notice-title", "buyer-name", DATES],
            "page": 1,
            "limit": 3,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["notices"]


def run(decide, fetch, record):
    notices = {}
    seen = set()
    history = []

    def step(role, goal, actions):
        decision = decide(goal, history, actions)
        if not isinstance(decision, dict):
            raise ValueError(f"{role} must return a tool decision")
        action = decision.get("action")
        notice = decision.get("notice")
        reason = decision.get("reason")
        if (
            action not in actions
            or not isinstance(notice, str)
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            raise ValueError(f"Invalid {role} decision")
        record({"role": role, "decision": decision})
        return action, notice

    def observe(role, tool, value):
        event = {"role": role, "tool": tool, "result": value}
        history.append(event)
        record(event)

    scout = (
        "Scout Italian contracts for a bidder tracking staffing, reception and on-site services. "
        "Search TED and compare ALL returned titles before choosing an action. Prioritize a tender explicitly "
        "for staffing, reception, or on-site services. Supply-only purchases are outside scope. "
        "If the best relevant title has not been inspected, choose inspect_notice with its publication number. "
        "Only hand off an inspected notice whose title matches the bidder. If every title is clearly outside "
        "scope, choose dismiss. Inspect a notice if its title leaves room for doubt."
    )
    step("scout", scout, ["search_ted"])
    for row in fetch():
        key = row["publication-number"]
        if not re.fullmatch(r"[0-9]{1,6}-[0-9]{4}", key):
            raise ValueError("Invalid TED publication number")
        notices[key] = row
    observe("scout", "search_ted", {k: pick_text(v.get("notice-title"))[:600] for k, v in notices.items()})
    if not notices:
        return {"outcome": "empty_feed"}

    while True:
        actions = ["inspect_notice", "dismiss"] if len(seen) < len(notices) else ["dismiss"]
        if seen:
            actions.append("handoff")
        action, key = step("scout", scout, actions)
        if action == "inspect_notice" and (key not in notices or key in seen):
            remaining = ", ".join(sorted(notices.keys() - seen))
            inspected = ", ".join(sorted(seen)) or "none"
            observe(
                "scout",
                "inspection_check",
                {
                    "message": f"Cannot inspect {key}. Only these IDs can be inspected: {remaining}. "
                    f"Already inspected and eligible for handoff: {inspected}."
                },
            )
            action, key = step("scout", scout, actions)
        if action == "dismiss":
            return {"outcome": "no_relevant_notice"}
        if action == "handoff":
            if key not in seen:
                raise ValueError("Scout handed off an uninspected notice")
            break
        if key not in notices or key in seen:
            raise ValueError("Scout must inspect a new notice from the feed")
        seen.add(key)
        observe(
            "scout",
            action,
            {
                "notice": key,
                "title": pick_text(notices[key].get("notice-title"))[:1500],
                "buyer": pick_text(notices[key].get("buyer-name"))[:600],
            },
        )

    reviewer = (
        f"Review notice {key}. First call read_lot_dates. Once you have the dates, compare the raw entries: "
        "different dates, an empty list, or any missing, ambiguous or malformed entry means flag_for_review. "
        "Only choose verify_submission_time if all entries are the same valid date. A time-zone offset "
        "does not give a submission hour."
    )
    history.clear()
    observe(
        "reviewer", "handoff", {"notice": key, "title": pick_text(notices[key].get("notice-title"))[:1500]}
    )
    _, requested = step("reviewer", reviewer, ["read_lot_dates"])
    if requested != key:
        raise ValueError("Reviewer requested a different notice")
    dates = notices[key].get(DATES, [])
    observe("reviewer", "read_lot_dates", {"notice": key, DATES: dates})
    for attempt in range(2):
        action, requested = step("reviewer", reviewer, ["flag_for_review", "verify_submission_time"])
        if requested != key:
            raise ValueError("Reviewer decided on a different notice")
        if action == "flag_for_review" or consistent_date(dates):
            break
        observe("reviewer", "date_check", {"error": "Evidence lacks a single valid, consistent lot date."})
        if attempt:
            action = "flag_for_review"
            record({"guard": "manual_review", "reason": "Two decisions failed the date evidence check."})
    return {
        "outcome": action,
        "notice": key,
        "lot_dates": dates,
        "source": f"https://ted.europa.eu/en/notice/-/detail/{key}",
    }


def consistent_date(dates):
    if not isinstance(dates, list) or not dates or any(date != dates[0] for date in dates):
        return False
    value = dates[0]
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}(?:Z|[+-](?:(?:0\d|1[0-3]):[0-5]\d|14:00))?", value
    ):
        return False
    try:
        datetime.strptime(value[:10], "%Y-%m-%d")
        return True
    except ValueError:
        return False


def execute(folder, backend, fetch, decide):
    """Serialize writers. A failed attempt leaves a trace and rolls back its review decisions."""
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    attempt = folder / run_id
    attempt.mkdir(parents=True)
    with (attempt / "trace.jsonl").open("x") as trace:
        reason = ""

        def record(event):
            nonlocal reason
            if "guard" in event:
                reason = event["reason"]
            elif "decision" in event:
                reason = event["decision"]["reason"]
            trace.write(json.dumps(event, ensure_ascii=False) + "\n")
            trace.flush()

        record({"started": now.isoformat(), "backend": backend, "query": QUERY})
        try:
            with ledger.transaction(folder) as db:
                batch = fetch()
                rows = {}
                pending = []
                for item in batch:
                    key = item["publication-number"]
                    if not isinstance(key, str) or not re.fullmatch(r"[0-9]{1,6}-[0-9]{4}", key):
                        raise ValueError("Invalid TED publication number")
                    evidence = {
                        "title": pick_text(item.get("notice-title"))[:1500],
                        "buyer": pick_text(item.get("buyer-name"))[:600],
                        "lot_dates": item.get(DATES, []),
                    }
                    if ledger.changed(db, key, evidence):
                        pending.append(item)
                        rows[key] = evidence
                record({"fetched": len(batch), "pending": len(pending), "candidates": rows})
                if pending:
                    result = run(decide, lambda: pending, record)
                    ledger.save(db, run_id, rows, result, reason)
                else:
                    result = {"outcome": "unchanged" if batch else "empty_feed"}
                (attempt / "result.tmp").write_text(json.dumps(result, indent=2) + "\n")
            (attempt / "result.tmp").replace(attempt / "result.json")
        except Exception as error:
            record({"outcome": "failed", "error_type": type(error).__name__})
            raise
        record(result)
        return attempt, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=BACKENDS, default="claude")
    parser.add_argument("--output", type=Path, default=Path("data/watch"))
    sub = parser.add_subparsers(dest="command")
    status = sub.add_parser("status", help="Summarize completed, failed and interrupted attempts by UTC day")
    status.add_argument("--days", type=int, default=7)
    sub.add_parser("queue", help="List up to 100 open reviews")
    close = sub.add_parser("resolve", help="Close one revision after checking its source")
    close.add_argument("notice")
    close.add_argument("run_id")
    close.add_argument("--note", required=True)
    args = parser.parse_args()
    if args.command == "status":
        if not 1 <= args.days <= 366:
            parser.error("--days must be between 1 and 366")
        print(json.dumps(summarize(args.output, args.days), indent=2))
    elif args.command == "queue":
        print(json.dumps(ledger.review_queue(args.output, limit=100), ensure_ascii=False, indent=2))
    elif args.command == "resolve":
        ledger.resolve(args.output, args.notice, args.run_id, args.note)
        print(f"Closed {args.notice} ({args.run_id})")
    else:
        folder, result = execute(
            args.output, args.backend, search, lambda *params: choose_action(args.backend, *params)
        )
        print(folder, json.dumps(result))
