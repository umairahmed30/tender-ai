import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.document_processing.document_text import Image, Page, pdf_pages, scan_pages
from tender_ai.extraction.deadlines import deadline_summary, notice_dates
from tender_ai.extraction.extract import candidates, extract


def deadlines(text):
    return [v for k, v, _ in candidates(Page(1, text, "text")) if k == "deadline"]


class DeadlineTests(unittest.TestCase):
    def test_table_date_time_and_ocr_spaces(self):
        self.assertEqual(deadlines("Bid deadline\n12 / 03 / 2027\nTime: 09 : 45"), ["2027-03-12 09:45"])
        self.assertEqual(
            deadlines("Termine per la presentazione delle offerte\nData:\n19.01.2027 ore 12.00"),
            ["2027-01-19 12:00"],
        )

    def test_unrelated_row(self):
        self.assertFalse(deadlines("Bid deadline\nOpening date\n01/05/2027 12:00"))

    def test_blank_is_not_a_document_date(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "example.txt"
            path.write_text("L’offerta deve pervenire entro le ore ____ del giorno ______.")
            result = extract([path], ["2027-01-29+01:00"])
            info = result["deadline_summary"]
            self.assertEqual(info["status"], "ted_only")
            self.assertEqual(info["referral"]["reason"], "blank")
            self.assertEqual(info["ted_dates"], ["2027-01-29"])
            self.assertTrue(info["review"])
            self.assertFalse(result["fields"]["deadline"])

    def test_portal_without_ted(self):
        docs = [
            dict(
                path="notice.pdf",
                pages=[
                    dict(number=3, text="L'offerta deve pervenire entro il giorno indicato in Piattaforma.")
                ],
            )
        ]
        result = deadline_summary([], [], docs)
        self.assertEqual(result["status"], "missing")
        self.assertEqual(result["referral"]["page"], 3)
        self.assertEqual(result["referral"]["reason"], "portal")

    def test_ambiguous_times_and_invalid_dates(self):
        self.assertEqual(notice_dates(["2027-02-30", None, "", "2027-01-01+01:00"]), ["2027-01-01"])
        matches = [{"value": "2027-01-01"}, {"value": "2027-01-01 12:00"}]
        self.assertEqual(deadline_summary(matches, ["2027-01-01"], [])["status"], "same_date")
        matches.append({"value": "2027-01-01 14:00"})
        self.assertEqual(deadline_summary(matches, ["2027-01-01"], [])["status"], "review")

    def test_xml(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "notice.xml"
            path.write_text("<root><label>Bid deadline</label><date>2027-01-10</date></root>")
            result = extract([path])
            self.assertEqual(result["fields"]["deadline"][0]["value"], "2027-01-10")

    def test_large_image_with_selectable_header(self):
        png = BytesIO()
        Image.new("L", (32, 32)).save(png, format="PNG")
        header = b"Information about this public tender from the authority"
        listing = (
            b"1 0 image 1500 2100 rgb 3 8 jpeg no 7 0 200 200 1M 10%\n"
            b"2 1 image 120 150 rgb 3 8 jpeg no 7 0 200 200 1M 10%"
        )
        with patch("tender_ai.document_processing.document_text.run", return_value=listing):
            self.assertEqual(scan_pages("notice.pdf"), {1})
        with (
            patch(
                "tender_ai.document_processing.document_text.run",
                side_effect=[header, listing, png.getvalue()],
            ),
            patch(
                "tender_ai.document_processing.document_text.ocr",
                return_value=Page(1, "Bid deadline 19/03/2027", "ocr", 91),
            ),
        ):
            page = pdf_pages("notice.pdf")[0]
        self.assertEqual(page.method, "text+ocr")
        self.assertIn(header.decode(), page.text)
        self.assertEqual(deadlines(page.text), ["2027-03-19"])


if __name__ == "__main__":
    unittest.main()
