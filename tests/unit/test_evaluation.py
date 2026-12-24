"""Unit tests for the labelled matching and retrieval evaluation harnesses."""

import json
import math
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.evaluation import matching as matching_eval
from tender_ai.evaluation import retrieval as retrieval_eval

ROOT = Path(__file__).resolve().parents[2]


class FakeEncoder:
    """Small deterministic encoder used by the retrieval evaluation tests."""

    def __init__(self, rules, default=(0.0, 1.0, 0.0), model_id="fake-eval"):
        self.rules = [(needle.casefold(), vector) for needle, vector in rules]
        self.default = default
        self.model_id = model_id

    def encode(self, texts):
        """Return normalized vectors selected by substring rules."""
        vectors = []
        for text in texts:
            lowered = text.casefold()
            vector = next(
                (values for needle, values in self.rules if needle in lowered),
                self.default,
            )
            norm = math.sqrt(sum(value * value for value in vector)) or 1.0
            vectors.append([value / norm for value in vector])
        return vectors


PROFILE = {
    "name": "Test staffing agency",
    "annual_turnover_eur_ex_vat": {str(year): 200000 for year in range(2021, 2026)},
    "services": {"Temporary staffing": ["somministrazione di lavoro", "temporary staff"]},
    "cpv_prefixes": ["796"],
    "regions": ["Calabria"],
}


def matching_payload():
    """Return a minimal valid matching benchmark payload."""
    return {
        "profiles": {"staffing": PROFILE},
        "cases": [
            {
                "id": "shortlist",
                "profile": "staffing",
                "tender_id": "T-2026",
                "today": "2026-12-17",
                "expected": {
                    "decision": "shortlist",
                    "min_score": 70,
                    "signals": {"services": "pass", "cpv": "pass", "region": "pass"},
                    "evidence_contains": {"cpv": "79620000", "region": "ITF61"},
                },
            }
        ],
        "aggregate": {
            "profile": "staffing",
            "today": "2026-12-17",
            "expected_decisions": {"T-2026": "shortlist", "MISSING": "reject"},
        },
    }


def matching_db():
    """Create an in-memory database with one matching tender."""
    db = sqlite3.connect(":memory:")
    db.execute(
        """CREATE TABLE tenders (
            tender_id TEXT PRIMARY KEY,
            title TEXT,
            buyer TEXT,
            publication_date TEXT,
            raw_path TEXT,
            local_paths TEXT,
            cpv_codes TEXT,
            place_of_performance TEXT)"""
    )
    db.execute(
        """CREATE TABLE document_pages (
            tender_id TEXT,
            path TEXT,
            page INTEGER,
            text TEXT)"""
    )
    db.execute(
        "INSERT INTO tenders VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "T-2026",
            "Servizi di somministrazione di lavoro",
            "Comune",
            "2026-12-01",
            None,
            '["docs/disciplinare.pdf"]',
            '["79620000"]',
            '["ITF61"]',
        ),
    )
    return db


def retrieval_db(pages=True):
    """Create an in-memory database with one tender and optional page text."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE tenders (tender_id TEXT PRIMARY KEY)")
    db.execute(
        """CREATE TABLE document_pages (
            tender_id TEXT,
            path TEXT,
            page INTEGER,
            text TEXT)"""
    )
    db.execute("INSERT INTO tenders VALUES ('T-2026')")
    if pages:
        db.execute(
            "INSERT INTO document_pages VALUES (?, ?, ?, ?)",
            (
                "T-2026",
                "docs/disciplinare.pdf",
                18,
                "Termine ultimo per la presentazione delle offerte: 11/01/2027 12:00.",
            ),
        )
    return db


class MatchingEvaluationTests(unittest.TestCase):
    def test_repository_benchmark_loads(self):
        benchmark = matching_eval.load_benchmark(ROOT / "benchmarks/matching.json")
        self.assertIn("staffing-south", benchmark["profiles"])
        self.assertTrue(benchmark["cases"])
        self.assertIn("expected_decisions", benchmark["aggregate"])

    def test_load_benchmark_rejects_typos_and_missing_profiles(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "matching.json"
            variants = []
            duplicate = matching_payload()
            duplicate["cases"].append(dict(duplicate["cases"][0]))
            variants.append(duplicate)
            unknown = matching_payload()
            unknown["cases"][0]["profile"] = "absent"
            variants.append(unknown)
            bad_inline = matching_payload()
            bad_inline["cases"][0]["profile"] = {"name": "missing services"}
            variants.append(bad_inline)
            bad_decision = matching_payload()
            bad_decision["cases"][0]["expected"]["decision"] = "maybe"
            variants.append(bad_decision)
            bad_signal = matching_payload()
            bad_signal["cases"][0]["expected"]["signals"] = {"services": "ok"}
            variants.append(bad_signal)
            bad_score = matching_payload()
            bad_score["cases"][0]["expected"]["min_score"] = 101
            variants.append(bad_score)
            bad_evidence = matching_payload()
            bad_evidence["cases"][0]["expected"]["evidence_contains"] = {"cpv": 79620000}
            variants.append(bad_evidence)
            bad_aggregate = matching_payload()
            bad_aggregate["aggregate"]["expected_decisions"] = {"T-2026": "unknown"}
            variants.append(bad_aggregate)
            no_cases = matching_payload()
            no_cases["cases"] = []
            variants.append(no_cases)
            for payload in variants:
                path.write_text(json.dumps(payload), encoding="utf-8")
                with self.subTest(payload=payload):
                    with self.assertRaises(ValueError):
                        matching_eval.load_benchmark(path)

    def test_check_result_reports_each_failed_expectation(self):
        result = {
            "tender_id": "T-2026",
            "title": "Titolo",
            "buyer": "Comune",
            "deadline": "2027-01-11",
            "score": 81,
            "decision": "shortlist",
            "signals": [
                {"name": "services", "status": "pass", "evidence": ["temporary staff"]},
                {"name": "cpv", "status": "pass", "evidence": ["79620000"]},
            ],
        }
        self.assertEqual(
            matching_eval.check_result(
                result,
                {
                    "decision": "shortlist",
                    "signals": {"services": "pass"},
                    "evidence_contains": {"services": "temporary"},
                },
            ),
            [],
        )
        failures = matching_eval.check_result(
            result,
            {
                "decision": "reject",
                "signals": {"services": "fail", "region": "pass"},
                "min_score": 90,
                "max_score": 80,
                "evidence_contains": {"cpv": "909"},
            },
        )
        self.assertEqual(len(failures), 6)
        self.assertTrue(any("decision" in failure for failure in failures))
        self.assertTrue(any("region" in failure for failure in failures))

    def test_evaluate_scores_cases_aggregate_and_missing_notices(self):
        payload = matching_payload()
        benchmark = matching_eval.load_benchmark(self._write_payload(payload))
        db = matching_db()
        self.addCleanup(db.close)
        rows, aggregate = matching_eval.evaluate(benchmark, db)
        stats = matching_eval.totals(rows)
        self.assertEqual(stats["correct"], 2)
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["skipped"], 1)
        self.assertEqual(aggregate["evaluated"], 1)
        self.assertEqual(aggregate["decisions"], {"shortlist": 1})
        self.assertEqual([row["outcome"] for row in rows], ["correct", "correct", "skipped"])
        report = {
            "summary": stats,
            "aggregate": aggregate,
            "checks": rows,
        }
        text = matching_eval.markdown(report)
        self.assertIn("# Matching benchmark", text)
        self.assertIn("Skipped", text)
        self.assertIn("MISSING", text)

    def _write_payload(self, payload):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "matching.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path


class RetrievalEvaluationTests(unittest.TestCase):
    def test_repository_qa_cases_load(self):
        cases = retrieval_eval.load_cases(ROOT / "benchmarks/qa.json")
        self.assertGreaterEqual(len(cases), 30)
        self.assertTrue(any(case.get("expect_refusal") for case in cases))

    def test_load_cases_rejects_invalid_labels(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "qa.json"
            variants = [
                [],
                [{"id": "x", "tender_id": "T", "question": "Q"}],
                [
                    {"id": "x", "tender_id": "T", "question": "Q", "contains": ["a"]},
                    {"id": "x", "tender_id": "T", "question": "Q", "contains": ["b"]},
                ],
                [
                    {
                        "id": "x",
                        "tender_id": "T",
                        "question": "Q",
                        "sources": [{"file_contains": "a", "page": 0}],
                    }
                ],
                [{"id": "x", "tender_id": "T", "question": "Q", "contains": [1]}],
            ]
            for payload in variants:
                path.write_text(json.dumps(payload), encoding="utf-8")
                with self.subTest(payload=payload):
                    with self.assertRaises(ValueError):
                        retrieval_eval.load_cases(path)

    def test_normalize_and_source_matching(self):
        self.assertEqual(retrieval_eval.normalize("  2 %  "), "2%")
        self.assertEqual(retrieval_eval.normalize("9.12.2026"), "9/12/2026")
        citations = [{"source": "data/docs/T/disciplinare-rev.01.pdf", "page": 18}]
        self.assertTrue(
            retrieval_eval.source_match(citations, [{"file_contains": "disciplinare", "page": 18}])
        )
        self.assertFalse(
            retrieval_eval.source_match(citations, [{"file_contains": "disciplinare", "page": 19}])
        )
        self.assertFalse(retrieval_eval.source_match(citations, [{"file_contains": "bando", "page": 18}]))
        self.assertTrue(retrieval_eval.source_match(citations, []))

    def test_score_answer_checks_facts_citations_and_refusals(self):
        citation = {
            "source": "data/docs/T/disciplinare.pdf",
            "page": 18,
            "label": "disciplinare.pdf, p. 18",
            "excerpt": "11/01/2027",
            "score": 1.0,
        }
        result = {
            "answer": "La scadenza è 11/01/2027 [disciplinare.pdf, p. 18].",
            "mode": "extractive",
            "top_score": 1.0,
            "citations": [citation],
        }
        case = {
            "contains": ["11/01/2027"],
            "sources": [{"file_contains": "disciplinare", "page": 18}],
        }

        def scored(case_data, answer_result):
            """Attach case metadata to a scored answer, like ``evaluate`` does."""
            return {
                "contains": case_data.get("contains") or [],
                "expect_refusal": bool(case_data.get("expect_refusal", False)),
                **retrieval_eval.score_answer(case_data, answer_result),
            }

        row = scored(case, result)
        self.assertEqual(row["outcome"], "correct")
        self.assertTrue(row["keyword_ok"])
        self.assertTrue(row["citation_ok"])
        self.assertTrue(row["refusal_ok"])

        wrong_citation = scored(
            {**case, "sources": [{"file_contains": "disciplinare", "page": 19}]},
            result,
        )
        self.assertEqual(wrong_citation["outcome"], "wrong")
        self.assertFalse(wrong_citation["citation_ok"])

        refusal = scored(
            {"expect_refusal": True},
            {"answer": "Not enough evidence", "mode": "refusal", "citations": [], "top_score": 0.1},
        )
        self.assertEqual(refusal["outcome"], "correct")
        self.assertTrue(refusal["refusal_ok"])
        missing = scored(
            {"expect_refusal": True},
            result,
        )
        self.assertEqual(missing["outcome"], "wrong")

        stats = retrieval_eval.totals([row, wrong_citation, refusal, missing])
        self.assertEqual(stats["correct"], 2)
        self.assertEqual(stats["total"], 4)
        self.assertEqual(stats["keyword_correct"], 2)
        self.assertEqual(stats["citation_correct"], 1)
        self.assertEqual(stats["refusal_correct"], 1)

    def test_evaluate_indexes_answers_and_skips_missing_pages(self):
        cases = [
            {
                "id": "deadline",
                "tender_id": "T-2026",
                "question": "What is the bid submission deadline?",
                "contains": ["11/01/2027"],
                "sources": [{"file_contains": "disciplinare", "page": 18}],
            },
            {
                "id": "no-pages",
                "tender_id": "EMPTY-2026",
                "question": "What is the deadline?",
                "contains": ["2027"],
            },
            {
                "id": "missing",
                "tender_id": "MISSING-2026",
                "question": "What is the deadline?",
                "contains": ["2027"],
            },
        ]
        db = retrieval_db()
        db.execute("INSERT INTO tenders VALUES ('EMPTY-2026')")
        self.addCleanup(db.close)
        encoder = FakeEncoder(
            rules=[
                ("bid submission deadline", (1.0, 0.0, 0.0)),
                ("11/01/2027", (0.95, 0.05, 0.0)),
            ],
            default=(0.0, 0.0, 1.0),
        )
        rows, skipped = retrieval_eval.evaluate(cases, db, encoder, top_k=5)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["outcome"], "correct")
        self.assertEqual(rows[1]["outcome"], "skipped")
        self.assertEqual(rows[2]["outcome"], "skipped")
        self.assertEqual(set(skipped), {"EMPTY-2026", "MISSING-2026"})
        stats = retrieval_eval.totals(rows)
        self.assertEqual(stats["correct"], 1)
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["skipped"], 2)
        text = retrieval_eval.markdown(
            {
                "mode": "extractive",
                "top_k": 5,
                "summary": stats,
                "skipped": skipped,
                "checks": rows,
            }
        )
        self.assertIn("# RAG benchmark", text)
        self.assertIn("No extracted document pages", text)

    def test_evaluate_requires_pages_for_indexing(self):
        db = retrieval_db(pages=False)
        self.addCleanup(db.close)
        encoder = FakeEncoder(rules=[])
        cases = [{"id": "x", "tender_id": "T-2026", "question": "Q", "contains": ["x"]}]
        rows, skipped = retrieval_eval.evaluate(cases, db, encoder)
        self.assertEqual(rows[0]["outcome"], "skipped")
        self.assertEqual(skipped["T-2026"], "No extracted document pages for this tender")


if __name__ == "__main__":
    unittest.main()
