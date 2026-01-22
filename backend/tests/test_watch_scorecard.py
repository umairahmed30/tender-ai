import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))
from model_watch import score  # noqa: E402


class ScorecardTests(unittest.TestCase):
    def test_guard_does_not_hide_wrong_first_decision(self):
        case = {
            "expected": {"outcome": "flag_for_review", "notice": "7-2027"},
            "notices": [{"publication-number": "7-2027", "deadline-receipt-tender-date-lot": []}],
        }
        result = {"outcome": "flag_for_review", "notice": "7-2027", "lot_dates": []}
        events = [
            {"role": "reviewer", "decision": {"action": action}}
            for action in ["read_lot_dates", "verify_submission_time", "flag_for_review"]
        ]
        checks = score(case, result, events, [result])
        self.assertTrue(checks["disposition"])
        self.assertFalse(checks["first_review_decision"])

    def test_missing_and_duplicate_queue_items_fail(self):
        case = {
            "expected": {"outcome": "flag_for_review", "notice": "7-2027"},
            "notices": [{"publication-number": "7-2027"}],
        }
        result = {"outcome": "flag_for_review", "notice": "7-2027", "lot_dates": []}
        for queue in [[], [result, result]]:
            self.assertFalse(score(case, result, [], queue)["queue"])
