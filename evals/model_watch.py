"""Measure fresh model decisions on synthetic notices with fixed expected dispositions."""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from tender_ai.watch.daily import DATES, execute  # noqa: E402
from tender_ai.watch.ledger import review_queue  # noqa: E402
from tender_ai.watch.models import BACKENDS, choose_action  # noqa: E402


def score(case, result, events, queue):
    expected = case["expected"]
    key = expected.get("notice")
    matches = [item for item in case["notices"] if item["publication-number"] == key]
    dates = matches[0].get(DATES, []) if matches else None
    review_decisions = [
        e["decision"]["action"]
        for e in events
        if e.get("role") == "reviewer"
        and "decision" in e
        and e["decision"]["action"] != "read_lot_dates"
    ]
    return {
        "disposition": result["outcome"] == expected["outcome"],
        "selected_notice": result.get("notice") == key,
        "raw_dates": result.get("lot_dates") == dates,
        "queue": [(r["notice"], r["outcome"], r["lot_dates"]) for r in queue]
        == ([(key, expected["outcome"], dates)] if key else []),
        "first_review_decision": review_decisions[:1]
        == ([expected["outcome"]] if key else []),
    }


def evaluate(backend, folder):
    cases = json.loads((ROOT / "evals/watch_cases.json").read_text())
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    for case in cases:
        started = time.monotonic()
        store = folder / case["name"]
        row = {"case": case["name"], "expected": case["expected"]}
        try:
            attempt, result = execute(
                store,
                backend,
                lambda: case["notices"],
                lambda *args: choose_action(backend, *args),
            )
            events = [
                json.loads(line)
                for line in (attempt / "trace.jsonl").read_text().splitlines()
            ]
            row.update(
                actual=result["outcome"],
                checks=score(case, result, events, review_queue(store)),
                model_decisions=sum("decision" in event for event in events),
            )
            row["passed"] = all(row["checks"].values())
        except Exception as error:
            row.update(passed=False, error_type=type(error).__name__)
        row["seconds"] = round(time.monotonic() - started, 2)
        rows.append(row)
        print(case["name"], "PASS" if row["passed"] else "FAIL", flush=True)
    artifact = {
        "backend": backend,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "inputs": "synthetic",
        "passed": sum(row["passed"] for row in rows),
        "total": len(rows),
        "cases": rows,
    }
    (folder / "scorecard.json").write_text(json.dumps(artifact, indent=2) + "\n")
    return artifact


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=BACKENDS, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/model-evals"))
    args = parser.parse_args()
    folder = args.output / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    report = evaluate(args.backend, folder)
    print(folder / "scorecard.json")
    sys.exit(0 if report["passed"] == report["total"] else 1)
