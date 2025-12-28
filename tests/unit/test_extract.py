import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.document_processing.document_text import Image, Page, ocr
from tender_ai.extraction.extract import candidates, extract


def values(text, key):
    return [value for field, value, _ in candidates(Page(1, text, "text")) if field == key]


class ExtractionTests(unittest.TestCase):
    def test_deadline_table(self):
        rows = """Richiesta chiarimenti 28/12/2026 12:00
        FINE PERIODO PER IL CARICAMENTO TELEMATICO DELLA
        DOCUMENTAZIONE AMMINISTRATIVA, TECNICA ED ECONOMICA 11/01/2027 12:00
        Apertura offerte 12/01/2027 14:00"""
        self.assertEqual(values(rows, "deadline"), ["2027-01-11 12:00"])

    def test_month_and_time_before_date(self):
        rows = """L’offerta deve pervenire, a pena di irricevibilità,
        entro e non oltre le ore 12.00 del giorno 25 gennaio 2027
        La prima seduta telematica ha luogo il giorno 25 gennaio 2027, alle ore 14:00."""
        self.assertEqual(values(rows, "deadline"), ["2027-01-25 12:00"])

    def test_invalid_date(self):
        self.assertEqual(values("Bid deadline 31/02/2027", "deadline"), [])

    def test_english(self):
        text = """Bid deadline 1 March 2027 at 09:30
        Estimated contract value EUR 800,000.00
        CPV 12345678-9
        Minimum turnover EUR 400,000
        Penalty of 1% per day"""
        self.assertEqual(values(text, "deadline"), ["2027-03-01 09:30"])
        self.assertEqual(values(text, "contract_value"), ["EUR 800,000.00"])
        self.assertEqual(values(text, "cpv"), ["12345678-9"])
        self.assertTrue(values(text, "eligibility"))
        self.assertTrue(values(text, "penalties"))

    def test_separate_amounts(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "example.txt"
            file.write_text("""Importo complessivo stimato per interferenze pari a € 300,00
            Importo a base di gara € 2.604.102,18
            Il valore globale stimato dell’appalto è pari ad €
            5.660.755,02, IVA esclusa.""")
            amounts = extract([file])["fields"]["contract_value"]
            self.assertEqual([item["value"] for item in amounts], ["€ 5.660.755,02", "€ 2.604.102,18"])
            self.assertTrue(all(item["review"] for item in amounts))

    def test_ted_conflict_and_failed_file(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "example.txt"
            file.write_text("Bid deadline 11/12/2027")
            report = extract([file.with_suffix(".pdf"), file], ["2027-01-11"])
            self.assertTrue(report["fields"]["deadline"][0]["review"])
            self.assertIn("could not be read", report["warnings"][0])

    def test_blank(self):
        page = ocr(Image.new("L", (300, 300), "white"), 1)
        self.assertTrue(page.review)
        self.assertFalse(list(candidates(page)))


if __name__ == "__main__":
    unittest.main()
