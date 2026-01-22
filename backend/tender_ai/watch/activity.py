"""Summarize daily operation from local run artifacts, including interrupted attempts."""

import json
from collections import Counter
from datetime import datetime, timedelta, timezone

OUTCOMES = {"empty_feed", "unchanged", "no_relevant_notice", "verify_submission_time", "flag_for_review"}


def summarize(folder, days=7, today=None):
    today = today or datetime.now(timezone.utc).date()
    first = today - timedelta(days=days - 1)
    per_day = {}
    backends = Counter()
    for path in sorted(folder.glob("*/trace.jsonl")):
        try:
            day = datetime.strptime(path.parent.name, "%Y%m%dT%H%M%S%fZ").date()
        except ValueError:
            continue
        if not first <= day <= today:
            continue
        counts = per_day.setdefault(day.isoformat(), Counter())
        backend = "unknown"
        outcome = "incomplete"
        try:
            with path.open() as stream:
                start = json.loads(next(stream))
                backend = start["backend"]
                last = start
                for line in stream:
                    last = json.loads(line)
            if last.get("outcome") == "failed":
                outcome = "failed"
            elif last.get("outcome") in OUTCOMES:
                result = json.loads(path.with_name("result.json").read_text())
                if result == last:
                    outcome = result["outcome"]
        except (ValueError, KeyError, OSError, StopIteration, TypeError):
            pass
        counts[outcome] += 1
        backends[backend] += 1
    return {
        "from_utc": first.isoformat(),
        "through_utc": today.isoformat(),
        "days_with_completed_runs": sum(bool(OUTCOMES.intersection(counts)) for counts in per_day.values()),
        "attempts_by_backend": dict(backends),
        "outcomes_by_day": per_day,
    }
