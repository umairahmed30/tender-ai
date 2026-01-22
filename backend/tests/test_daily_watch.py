import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tender_ai.watch.daily import DATES, run


class WatchTests(unittest.TestCase):
    key = "123-2027"

    def review(self, dates, outcome="flag_for_review"):
        actions = ["search_ted", "inspect_notice", "handoff", "read_lot_dates", outcome, outcome]
        decisions = [{"action": act, "notice": self.key, "reason": "test"} for act in actions]
        notice = {"publication-number": self.key, "notice-title": "Reception services", DATES: dates}
        events = []
        result = run(Mock(side_effect=decisions), lambda: [notice], events.append)
        self.assertIn(len([e for e in events if "decision" in e]), [5, 6])
        return result

    def test_multi_lot_handoff_preserves_evidence(self):
        dates = ["2027-03-19", "2027-04-04"]
        self.assertEqual(self.review(dates)["lot_dates"], dates)
        self.assertEqual(self.review(dates, "verify_submission_time")["outcome"], "flag_for_review")

    def test_consistent_dates_and_missing_dates(self):
        valid = self.review(["2027-03-19+01:00"] * 2, "verify_submission_time")
        self.assertEqual(valid["outcome"], "verify_submission_time")
        self.assertEqual(self.review([])["outcome"], "flag_for_review")
        for dates in [[], ["2027-02-31"], ["2027-03-19+99:99"], ["soon"], [None]]:
            self.assertEqual(self.review(dates, "verify_submission_time")["outcome"], "flag_for_review")

    def test_duplicate_inspection_gets_one_correction(self):
        actions = [
            "search_ted",
            "inspect_notice",
            "inspect_notice",
            "handoff",
            "read_lot_dates",
            "verify_submission_time",
        ]
        decisions = [{"action": act, "notice": self.key, "reason": "test"} for act in actions]
        notice = {"publication-number": self.key, "notice-title": "Reception", DATES: ["2027-03-19"]}
        other = {"publication-number": "13-2027", "notice-title": "Printer supplies"}
        events = []
        result = run(Mock(side_effect=decisions), lambda: [notice, other], events.append)
        self.assertEqual(result["notice"], self.key)
        correction = next(e for e in events if e.get("tool") == "inspection_check")
        self.assertIn("13-2027", correction["result"]["message"])

    def test_bad_action_stops_before_fetch(self):
        fetch = Mock()
        with self.assertRaises(ValueError):
            run(lambda *_: {"action": "publish", "notice": "", "reason": ""}, fetch, lambda _: None)
        fetch.assert_not_called()

    def test_empty_feed_uses_one_decision(self):
        decide = Mock(
            return_value={"action": "search_ted", "notice": "", "reason": "Look for recent notices"}
        )
        self.assertEqual(run(decide, list, lambda _: None), {"outcome": "empty_feed"})
        decide.assert_called_once()
