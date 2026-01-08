import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.document_processing.document_text import Page
from tender_ai.extraction.extract import extract
from tender_ai.reports.checklist import render_checklist


def sample(text, method="text"):
    return extract([Path("buyer instructions.pdf")], page_reader=lambda _: [Page(3, text, method)])


class ChecklistTests(unittest.TestCase):
    def test_documents_and_conditions(self):
        text = """Required documents:
- Application form
- Power of attorney if applicable
- Tax certificate
- Proof of insurance"""
        items = sample(text)["checklist"]["documents"]
        self.assertEqual(
            {i["title"]: i["status"] for i in items},
            {
                "Application form": "required",
                "Tax certificate": "required",
                "Power of attorney": "conditional",
                "Additional document": "required",
            },
        )
        for i in items:
            self.assertIn(i["evidence"], " ".join(text.split()))
            self.assertEqual(i["page"], 3)

    def test_optional_visit_and_booking(self):
        rows = sample(
            "Il sopralluogo è facoltativo.\nLa richiesta di sopralluogo deve riportare il nominativo."
        )["checklist"]["visit"]
        self.assertEqual([x["status"] for x in rows], ["optional"])

    def test_negated_visit_and_guarantee(self):
        report = sample("Non è previsto alcun sopralluogo.\nNo bid bond is required.")
        for topic in ("visit", "guarantee"):
            self.assertEqual(report["checklist"][topic][0]["status"], "not_required")
        self.assertNotIn("- [ ]", render_checklist(report, Path("checklist.md")))

    def test_conflicting_duration(self):
        result = sample("Contract duration 24 months.\nContract duration 28 months.")
        rows = result["checklist"]["duration"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(i["conflict"] for i in rows))

    def test_duration_stated_as_a_sentence(self):
        for text, expected in (
            ("L’accordo quadro ha la durata di 4 anni (156 settimane) dalla sottoscrizione.", "4 anni"),
            ("Il contratto avrà durata di 12 mesi con decorrenza dal 01/04/2027.", "12 mesi"),
        ):
            with self.subTest(text=text):
                rows = sample(text)["checklist"]["duration"]
                self.assertEqual([row["detail"] for row in rows], [expected])

    def test_other_durations_are_not_the_contract_duration(self):
        for text in (
            "La garanzia ha una durata di 24 mesi.",
            "In caso di proroga il contratto avrà durata di 6 mesi.",
        ):
            with self.subTest(text=text):
                self.assertEqual(sample(text)["checklist"]["duration"], [])

    def test_ocr_cannot_confirm_a_requirement(self):
        report = sample("A site visit is mandatory.", "ocr")
        self.assertEqual(report["checklist"]["visit"][0]["status"], "review")

    def test_scoring_and_amounts(self):
        result = sample("""Minimum annual turnover of EUR 500,000.
Bidders must have 3 years of relevant experience.
Suppliers must hold ISO 9001 certification.
A bid guarantee of 2% is required.
Bids must be submitted through the electronic portal.
Punteggio massimo
Offerta tecnica 70
Offerta economica 30""")
        groups = result["checklist"]
        self.assertEqual(groups["financial"][0]["detail"], "EUR 500,000")
        self.assertEqual(groups["guarantee"][0]["detail"], "2%")
        self.assertEqual(groups["certifications"][0]["title"], "ISO 9001")
        self.assertEqual(groups["technical"][0]["status"], "required")
        self.assertEqual(groups["submission"][0]["status"], "required")
        self.assertEqual([x["detail"] for x in groups["evaluation"]], ["70 points", "30 points"])
        self.assertIn("buyer%20instructions.pdf#page=3", render_checklist(result, Path("out.md")))

    def test_optional_services_are_separate(self):
        report = sample(
            "Valore stimato € 100.000,00.\nLa stazione si riserva la facoltà di affidare\n"
            "nuovi servizi per un importo stimato complessivamente non superiore ad € 10.000,00"
        )
        self.assertEqual(
            [m["basis"] for m in report["fields"]["contract_value"]], ["estimate", "optional services"]
        )
        self.assertEqual(report["verification"]["contract_value"]["status"], "review")

    def test_visit_conflict_is_visible(self):
        report = sample("A site visit is mandatory.\nNo site visit is required.")
        self.assertTrue(all(row["conflict"] for row in report["checklist"]["visit"]))
        self.assertIn("Conflicting instructions", render_checklist(report, Path("draft.md")))

    def test_empty(self):
        self.assertFalse(any(sample("Contents only")["checklist"].values()))
