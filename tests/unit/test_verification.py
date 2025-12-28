import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.document_processing.document_text import Page
from tender_ai.extraction.extract import extract
from tender_ai.extraction.verification import verify_fields


class VerificationTests(unittest.TestCase):
    def sample(self, text, dates=(), method="text", path="notice.pdf", ai=False):
        return extract([Path(path)], dates, ai=ai, page_reader=lambda _: [Page(1, text, method)])

    def test_date_and_cpv_normalization(self):
        report = self.sample("Submission deadline 10 March 2027 at 15:00\nCPV 79620000 – 6", ["2027-03-10"])
        for key in ("deadline", "cpv"):
            self.assertEqual(report["verification"][key]["status"], "supported")
            self.assertTrue(report["fields"][key][0]["citation_checked"])
        self.assertEqual(report["verification"]["penalties"]["status"], "missing")

    def test_ted_only_conflict_or_missing_time(self):
        for text in ("", "Bid deadline 11/03/2027 12:00", "Bid deadline 10/03/2027"):
            report = self.sample(text, ["2027-03-10"])
            self.assertEqual(report["verification"]["deadline"]["status"], "review")

    def test_competing_values(self):
        report = self.sample("Estimated value €10,000\nEstimated value €20,000")
        self.assertEqual(report["verification"]["contract_value"]["status"], "review")

    def test_ocr_and_questionnaire(self):
        report = self.sample("CPV 79620000-6", method="text+ocr")
        self.assertIn("OCR", report["verification"]["cpv"]["reasons"][0])
        report = self.sample("Iscrizione in un registro commerciale", path="form.xml")
        self.assertIn("questionnaire", report["verification"]["eligibility"]["reasons"][0])

    def test_ai_suggestion(self):
        with patch("tender_ai.ai.semantic.encoder") as encoder:
            encoder.return_value.classify.return_value = [("deadline", 0.9, 0.5)]
            report = self.sample("All proposals must reach us before 10 March 2027 at 13:00", ai=True)
        self.assertEqual(report["verification"]["deadline"]["status"], "review")
        self.assertIn("AI", report["verification"]["deadline"]["reasons"][0])

    def test_wrong_citation_cannot_be_supported(self):
        report = self.sample("CPV 79620000-6")
        report["fields"]["cpv"][0]["page"] = 99
        checks = verify_fields(report["fields"], report["documents"], report["deadline_summary"], False)
        self.assertEqual(checks["cpv"]["status"], "review")
        self.assertFalse(report["fields"]["cpv"][0]["citation_checked"])


if __name__ == "__main__":
    unittest.main()
