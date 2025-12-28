"""Scoring examples that run without buyer files, OCR or a model."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.evaluation.benchmark import evaluate, load_cases, score, totals


class BenchmarkTests(unittest.TestCase):
    def test_later_correct_answer_does_not_hide_wrong_time(self):
        answers = [{"value": "2027-01-25 14:00"}, {"value": "2027-01-25 12:00"}]
        result = {"fields": {"deadline": answers}}
        check = score("deadline", ["2027-01-25 12:00", 1], result)
        self.assertEqual(check["outcome"], "wrong")

    def test_amount_and_page_are_scored_separately(self):
        result = {"fields": {"contract_value": [{"value": "€ 695.250,01", "page": 8}]}}
        row = score("contract_value", ["695250.01", 7], result)
        self.assertEqual(totals([row])["correct"], 1)
        self.assertEqual(totals([row])["correct_with_page"], 0)
        self.assertEqual(score("contract_value", ["695250.02", 8], result)["outcome"], "wrong")

    def test_checklist_units_and_rates(self):
        result = {
            "checklist": {
                "duration": [{"detail": "48 (quarantotto) mesi"}],
                "guarantee": [{"detail": "2 % · € 500"}],
            }
        }
        for field, value in [("duration", "48 mesi"), ("guarantee", "2%")]:
            self.assertEqual(score(field, [value, 1], result)["outcome"], "correct")
        self.assertEqual(score("duration", ["48 anni", 1], result)["outcome"], "wrong")

    def test_negative_examples_do_not_raise_accuracy(self):
        result = {"fields": {"deadline": [], "cpv": [{"value": "79620000-6"}]}}
        rows = [
            score("deadline", ["2027-01-11", 1], result),
            score("deadline", None, result),
            score("cpv", None, result),
        ]
        self.assertEqual(totals(rows)["total"], 1)
        self.assertEqual(totals(rows)["outcomes"], {"missing": 1, "correct absence": 1, "unexpected": 1})

    def test_unreadable_file_cannot_pass_a_negative_check(self):
        case = {"file": __file__, "group": "test", "expected": {"deadline": None}}
        empty = {
            "documents": [],
            "warnings": ["bad input"],
            "fields": {"deadline": []},
            "ai": {"status": "disabled"},
        }
        with patch("tender_ai.evaluation.benchmark.extract", return_value=empty):
            rows, skipped = evaluate([case, dict(case, file=__file__ + ".absent")], False)
        self.assertEqual(rows[0]["outcome"], "unreadable")
        self.assertEqual(len(skipped), 1)

    def test_invalid_labels_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            for expected in [{"typo": None}, {"cpv": ["123", 0]}]:
                path.write_text(json.dumps([{"file": "a", "group": "text", "expected": expected}]))
                with self.assertRaises(ValueError):
                    load_cases(path)
