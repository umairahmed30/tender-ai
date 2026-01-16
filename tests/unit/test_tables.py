"""Exercise table layout and citations without requiring local buyer PDFs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.document_processing.document_text import Page
from tender_ai.extraction.extract import extract


def read(text, method="text"):
    return extract([Path("example.pdf")], page_reader=lambda _: [Page(8, text, method)])


class TableTests(unittest.TestCase):
    header = "Description                 CPV           Amount\n" + "   wrapped text\n" * 7

    def test_wrapped_header_and_multiple_lots(self):
        rows = (
            self.header
            + "First lot                34121000-1    € 450.000,00\nSecond lot               34121100 – 2  € 560.000,00"
        )
        result = read(rows)
        codes = result["fields"]["cpv"]
        self.assertEqual([c["value"] for c in codes], ["34121000-1", "34121100-2"])
        self.assertTrue(all(c["page"] == 8 and c["citation_checked"] and c["review"] for c in codes))
        self.assertFalse(result["fields"]["contract_value"])

    def test_unrelated_identifiers_are_ignored(self):
        for row in [
            "98765432-1",
            "                         98765432",
            "Section 2\n                         98765432-1",
        ]:
            with self.subTest(row=row):
                self.assertEqual(read(self.header + row)["fields"]["cpv"], [])

    def test_euro_column_preserves_total_and_evidence(self):
        text = "Voce   Importo (€)\nLotto 1   100.000,00\nValore globale stimato dell’appalto   387.715,30\nAltra voce € 55,00"
        for method in ("text", "ocr"):
            result = read(text, method)
            amounts = result["fields"]["contract_value"]
            self.assertEqual([a["value"] for a in amounts], ["387.715,30"])
            self.assertEqual(amounts[0]["basis"], "overall estimate")
            self.assertTrue(amounts[0]["citation_checked"])
            self.assertTrue(amounts[0]["review"])

    def test_ambiguous_prices_and_unrelated_headers(self):
        for row in [
            "Estimated value USD 580.00",
            "Estimated value 50.00 80.00",
            "Estimated value 20.00%",
            "Section 4\nEstimated value 150.00",
            "Estimated value of deposit 80.00",
        ]:
            with self.subTest(row=row):
                self.assertFalse(read("Description Amount (EUR)\n" + row)["fields"]["contract_value"])
        self.assertFalse(read("Estimated value 580.00")["fields"]["contract_value"])
