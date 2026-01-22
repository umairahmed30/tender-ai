"""Replay a recorded public TED run through the real harness without a model or network."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from tender_ai.watch.daily import DATES, execute  # noqa: E402
from tender_ai.watch.ledger import review_queue  # noqa: E402


def replay(path):
    events = [json.loads(line) for line in path.read_text().splitlines()]
    snapshot = next(event["candidates"] for event in events if "candidates" in event)
    notices = [
        {
            "publication-number": key,
            "notice-title": value["title"],
            "buyer-name": value["buyer"],
            DATES: value["lot_dates"],
        }
        for key, value in snapshot.items()
    ]
    decisions = iter(event["decision"] for event in events if "decision" in event)
    check = TestCase()
    with TemporaryDirectory() as folder:
        attempt, result = execute(Path(folder), "recorded", lambda: notices, lambda *_: next(decisions))
        check.assertIsNone(next(decisions, None), "The harness skipped recorded decisions")
        check.assertEqual(result, events[-1])
        actual = [json.loads(line) for line in (attempt / "trace.jsonl").read_text().splitlines()]
        check.assertEqual(
            [e for e in actual if "role" in e or "guard" in e],
            [e for e in events if "role" in e or "guard" in e],
        )
        if "notice" in result:
            queue = review_queue(folder)
            check.assertEqual(len(queue), 1)
            check.assertEqual(queue[0]["notice"], result["notice"])
            check.assertEqual(queue[0]["lot_dates"], result["lot_dates"])
        else:
            check.assertEqual(review_queue(folder), [])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "trace", nargs="?", type=Path, default=ROOT / "examples/daily-watch/stateful-run.jsonl"
    )
    print(json.dumps(replay(parser.parse_args().trace), indent=2))
