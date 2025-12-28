import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.matching.services import match_notice
from tender_ai.matching.turnover import best_three


class MatchingTests(unittest.TestCase):
    def test_match_english_alias_and_last_open_lot(self):
        services = {"Staffing": ["temporary staff", "staff"]}
        notice = {
            "notice-title": {"eng": "Temporary staff"},
            "deadline-receipt-tender-date-lot": ["2026-01-01", "2027-01-01"],
        }
        group, _, evidence = match_notice("Personale", notice, services, "2026-12-01")
        self.assertEqual(group, 0)
        self.assertEqual(len(evidence), 1)
        self.assertIsNone(match_notice("Stafford", {}, services, "2026-12-01"))

    def test_turnover_excludes_current_year_and_requires_full_history(self):
        history = {str(y): y for y in range(2020, 2027)}
        self.assertEqual([year for _, year in best_three(history, 2026)], [2025, 2024, 2023])
        del history["2021"]
        with self.assertRaises(ValueError):
            best_three(history, 2026)
