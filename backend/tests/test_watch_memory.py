import json
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tender_ai.watch import ledger
from tender_ai.watch.daily import DATES, execute


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.notice = {"publication-number": "1-2027", "notice-title": "Reception", DATES: ["2027-01-02"]}

    def run_watch(self, actions, batch=None):
        def decide():
            for action in actions:
                yield {"action": action, "notice": "1-2027", "reason": action}

        decisions = iter(decide())
        return execute(
            self.folder,
            "fixture",
            lambda: [self.notice] if batch is None else batch,
            lambda *_: next(decisions),
        )

    def test_duplicates_amendments_and_stale_human_decisions(self):
        steps = ["search_ted", "inspect_notice", "handoff", "read_lot_dates", "verify_submission_time"]
        first, _ = self.run_watch(steps)
        self.assertEqual(self.run_watch([])[1]["outcome"], "unchanged")
        ledger.resolve(self.folder, "1-2027", first.name, "Checked lot 1")
        self.assertFalse(ledger.review_queue(self.folder))
        self.notice[DATES] = []
        revised, _ = self.run_watch(steps[:-1] + ["flag_for_review"])
        self.assertEqual(ledger.review_queue(self.folder)[0]["run_id"], revised.name)
        with self.assertRaises(ValueError):
            ledger.resolve(self.folder, "1-2027", first.name, "Stale edit")
        self.assertEqual(self.run_watch([])[1]["outcome"], "unchanged")

    def test_failed_attempt_is_retryable(self):
        with self.assertRaises(ValueError):
            self.run_watch(["search_ted", "handoff"])
        attempt = next(self.folder.glob("*/trace.jsonl"))
        self.assertEqual(json.loads(attempt.read_text().splitlines()[-1])["outcome"], "failed")
        self.assertFalse(attempt.with_name("result.json").exists())
        self.run_watch(["search_ted", "inspect_notice", "dismiss"])
        self.assertEqual(self.run_watch([])[1]["outcome"], "unchanged")

    def test_retry_after_busy_writer(self):
        fetch = Mock(return_value=[])
        with ledger.transaction(self.folder):
            with self.assertRaises(sqlite3.OperationalError):
                execute(self.folder, "test", fetch, Mock())
        fetch.assert_not_called()
        self.assertEqual(execute(self.folder, "test", fetch, Mock())[1]["outcome"], "empty_feed")

    def test_unselected_candidate_remains_eligible(self):
        other = dict(self.notice, **{"publication-number": "2-2027"})
        self.run_watch(
            ["search_ted", "inspect_notice", "handoff", "read_lot_dates", "verify_submission_time"],
            batch=[self.notice, other],
        )
        evidence = {"title": "Reception", "buyer": "", "lot_dates": self.notice[DATES]}
        with ledger.transaction(self.folder) as db:
            self.assertTrue(ledger.changed(db, "2-2027", evidence))
            self.assertFalse(ledger.changed(db, "1-2027", evidence))
