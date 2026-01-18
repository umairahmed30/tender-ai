"""Test checking draft labels by hand."""

import json
import shutil
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from tender_ai.api.app import create_app
from tender_ai.database.connection import database
from tender_ai.database.pages import replace_pages
from tender_ai.evaluation import label_check, requirements

TURNOVER = "Il concorrente deve avere un fatturato globale non inferiore a € 1.800.000,00."


def pdf(text):
    """Build a one-page PDF with a line of text."""
    stream = f"BT /F1 12 Tf 60 700 Td ({text}) Tj ET".encode("latin-1", "replace")
    parts = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, places = b"%PDF-1.4\n", []
    for number, part in enumerate(parts, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, part)
    start = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % place for place in places)
    return out + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % start


class LabelTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        for target, value in (
            ("tender_ai.database.connection.DB_PATH", self.folder / "test.db"),
            ("tender_ai.evaluation.label_check.FOLDER", self.folder),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cases = [
            {
                "tender_id": "1-2026",
                "title": "Servizio di pulizia",
                "requirements": {"turnover": ["1800000", 1], "penalty_cap": None},
                "status": "draft",
            },
            {"tender_id": "2-2026", "requirements": {"turnover": ["x2", 3]}, "status": "draft"},
        ]
        self.file = self.folder / "unseen.json"
        self.file.write_text(json.dumps(self.cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.pdf = self.folder / "disciplinare.pdf"
        self.pdf.write_bytes(pdf("Fatturato globale 1.800.000,00 euro"))
        with database(initialize=True) as db:
            db.execute(
                "INSERT INTO tenders (tender_id, source, local_paths) VALUES ('1-2026', 'ted', ?)",
                (json.dumps([str(self.pdf), str(self.folder / "other.docx")]),),
            )
            rows = [
                (str(self.pdf), 1, TURNOVER),
                (str(self.pdf), 2, "Il fatturato si dimostra con i bilanci."),
                (str(self.folder / "other.docx"), 1, "Modello di domanda"),
            ]
            replace_pages(db, "1-2026", [("1-2026", *row) for row in rows])
        self.client = TestClient(create_app())

    def answer(self, result, tender_id="1-2026", field="turnover", **more):
        return self.client.put(f"/labels/unseen/{tender_id}/{field}", json={"result": result, **more})

    def saved(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def test_question_shows_the_right_page_first(self):
        found = self.client.get("/labels/unseen/1-2026/turnover").json()
        self.assertEqual(
            (found["value"], found["page"], found["number"], found["total"]), ("1800000", 1, 1, 3)
        )
        self.assertEqual([(p["name"], p["page"], p["named"]) for p in found["places"]][0][1:], (1, True))
        self.assertEqual(found["places"][0]["name"], "disciplinare.pdf")
        self.assertIn("1.800.000,00", found["places"][0]["excerpt"])
        self.assertIsNone(found["previous"])
        self.assertEqual(found["next"]["field"], "penalty_cap")
        self.assertEqual(self.client.get("/labels/unseen/1-2026/cpv").status_code, 404)
        self.assertEqual(self.client.get("/labels/other/1-2026/turnover").status_code, 404)
        self.assertEqual(self.client.get("/labels/..%2Fcases/1-2026/turnover").status_code, 404)

    def test_translation_and_the_note_for_an_italian_speaker(self):
        self.cases[0] |= {
            "files": {"turnover": str(self.pdf)},
            "quotes": {"turnover": "fatturato globale"},
            "quotes_en": {"turnover": "total turnover"},
            "unclear": {"turnover": "Two meanings"},
        }
        self.file.write_text(json.dumps(self.cases), encoding="utf-8")
        found = self.client.get("/labels/unseen/1-2026/turnover").json()
        self.assertEqual((found["quote_en"], found["unclear"]), ("total turnover", "Two meanings"))
        self.assertTrue(found["places"][0]["named"])
        listed = self.client.get("/labels").json()[0]["unclear"]
        self.assertEqual(listed, [{"set": "unseen", "tender_id": "1-2026", "field": "turnover"}])
        # After an answer it no longer waits for anybody.
        self.answer("correct")
        self.assertEqual(self.client.get("/labels").json()[0]["unclear"], [])

    def test_answers_are_saved_in_the_label_file(self):
        self.assertEqual(self.answer("correct").status_code, 204)
        self.assertEqual(self.saved()[0]["status"], "draft")
        self.assertEqual(self.answer("corrected", field="penalty_cap", value="10%", page=2).status_code, 204)
        case = self.saved()[0]
        self.assertEqual(case["requirements"], {"turnover": ["1800000", 1], "penalty_cap": ["10%", 2]})
        self.assertEqual(case["checks"]["penalty_cap"]["draft"], None)
        self.assertEqual(case["status"], "checked")
        # The untouched case stays exactly as it was.
        self.assertEqual(self.saved()[1], self.cases[1])
        overview = self.client.get("/labels").json()[0]
        self.assertEqual((overview["correct"], overview["corrected"], overview["total"]), (1, 1, 3))
        self.assertEqual(overview["next"]["tender_id"], "2-2026")

    def test_an_answer_can_be_changed(self):
        self.answer("corrected", value=None)
        self.assertIsNone(self.saved()[0]["requirements"]["turnover"])
        self.answer("corrected", value="x1.5 or 200000", page=4)
        self.assertEqual(self.saved()[0]["requirements"]["turnover"], ["x1.5 or 200000", 4])
        self.assertEqual(self.saved()[0]["checks"]["turnover"]["draft"], ["1800000", 1])
        # "Correct" always means that the draft was right.
        self.answer("correct")
        self.assertEqual(self.saved()[0]["requirements"]["turnover"], ["1800000", 1])
        self.assertNotIn("draft", self.saved()[0]["checks"]["turnover"])

    def test_wrong_forms_are_refused(self):
        before = self.file.read_text(encoding="utf-8")
        for more in (
            {"value": "1.800.000", "page": 1},
            {"value": "lots", "page": 1},
            {"value": "5000"},
            {"value": "5000", "page": 0},
            {"value": "1800000", "page": 1},
        ):
            with self.subTest(more=more):
                self.assertEqual(self.answer("corrected", **more).status_code, 422)
        self.assertEqual(self.answer("maybe").status_code, 422)
        self.assertEqual(self.answer("correct", tender_id="9-2026").status_code, 404)
        self.assertEqual(self.file.read_text(encoding="utf-8"), before)

    def test_every_draft_has_a_form_that_can_be_saved(self):
        self.assertEqual(label_check.FOLDER, self.folder)
        for file in (label_check.BACKEND_DIR / "benchmarks" / "labels").glob("*.json"):
            for case in json.loads(file.read_text(encoding="utf-8")):
                for field, label in label_check.labels(case):
                    for part in label[0].split(" or ") if label else []:
                        self.assertRegex(part, rf"^(?:{label_check.FIELDS[field][1]})$")

    def test_undecided_labels_are_not_scored(self):
        self.answer("unsure")
        with database() as db:
            rows, _ = requirements.evaluate(self.saved(), db)
        self.assertEqual([(row["tender_id"], row["field"]) for row in rows], [("1-2026", "penalty_cap")])
        self.assertIn("1 of 3", label_check.progress(self.saved()))
        self.assertIn("1 undecided", label_check.progress(self.saved()))
        self.assertIn("drafts", label_check.progress(self.cases))

    def test_italian_numbers(self):
        for text, value in (
            ("1.838.359,00", "1838359"),
            ("€1.800.000", "1800000"),
            ("0,5", "0.5"),
            ("10%;", "10"),
            ("1'000,50", "1000.5"),
            ("2.5", "2.5"),
        ):
            self.assertEqual(label_check.number_in(text), Decimal(value).normalize(), text)
        for text in ("art.", "1.2.3", "12/2026", ""):
            self.assertIsNone(label_check.number_in(text), text)

    @unittest.skipUnless(shutil.which("pdftoppm") and shutil.which("pdftotext"), "Poppler is not installed")
    def test_a_page_with_its_quotation_marked(self):
        address = "/tenders/1-2026/documents/disciplinare.pdf/pages/1/view"
        found = self.client.get(address, params={"quote": "globale 1.800.000,00 euro"}).json()
        self.assertEqual(
            (found["label"], found["image"], found["text"]), ("disciplinare.pdf", True, TURNOVER)
        )
        self.assertEqual(len(found["marks"]), 1)
        self.assertEqual(self.client.get(address).json()["marks"], [])
        # A Word file has no picture, and a page that was not read has no text.
        found = self.client.get("/tenders/1-2026/documents/other.docx/pages/1/view?quote=a").json()
        self.assertEqual((found["image"], found["marks"]), (False, []))
        for path in ("1-2026/documents/secret.pdf", "9-2026/documents/disciplinare.pdf"):
            self.assertEqual(self.client.get(f"/tenders/{path}/pages/1/view").status_code, 404)

    @unittest.skipUnless(shutil.which("pdftoppm") and shutil.which("pdftotext"), "Poppler is not installed")
    def test_page_picture_and_marks(self):
        page = self.client.get("/tenders/1-2026/documents/disciplinare.pdf/pages/1")
        self.assertEqual((page.status_code, page.headers["content-type"]), (200, "image/png"))
        self.assertTrue(page.content.startswith(b"\x89PNG"))
        address = "/labels/unseen/1-2026/turnover/marks?document=disciplinare.pdf&page=1"
        marks = self.client.get(address).json()
        self.assertEqual([mark["value"] for mark in marks], [False, True])
        self.assertTrue(all(0 <= edge <= 1 for mark in marks for edge in mark["box"]))
        for name, number, status in (
            ("disciplinare.pdf", 9, 422),
            ("disciplinare.pdf", 0, 422),
            ("other.docx", 1, 404),
            ("test.db", 1, 404),
            ("..%2Funseen.json", 1, 404),
        ):
            with self.subTest(name=name, number=number):
                found = self.client.get(f"/tenders/1-2026/documents/{name}/pages/{number}")
                self.assertEqual(found.status_code, status)


if __name__ == "__main__":
    unittest.main()
