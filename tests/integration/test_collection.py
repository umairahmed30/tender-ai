"""Run a small TED-to-buyer workflow without network access or the real database."""

import json
import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.database.connection import database
from tender_ai.downloader import collect_batch, public_pdf
from tender_ai.ingestion import ingest_ted

PAGE = "https://buyer.example/tender/12"
FILE = "https://buyer.example/disciplinare.pdf"
PDF = b"%PDF-1.4\nTest document"


def response(url, body, mime="application/pdf", status=200):
    result = requests.Response()
    result.url = url
    result.status_code = status
    result.headers["Content-Type"] = mime
    result._content = body
    result._content_consumed = True
    return result


class CollectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.notes = []

    def test_notice_to_buyer_documents(self):
        notice = {"publication-number": "12-2026", "BT-15-Lot": [PAGE]}
        with patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"):
            with database(initialize=True) as db:
                self.assertEqual(ingest_ted.save_notice(db, notice, "raw.json", True), "12-2026")
                self.assertIsNone(ingest_ted.save_notice(db, notice, "raw.json", True))
            with database(read_only=True) as db:
                links, status = db.execute("SELECT doc_urls, download_status FROM tenders").fetchone()
                self.assertEqual(status, "batch_queued")
        html = b'<a href="/disciplinare.pdf">Instructions</a><a href="/brochure.pdf">Brochure</a>'
        with (
            patch.object(collect_batch, "DOCS_DIR", self.folder),
            patch.object(
                public_pdf, "public_get", side_effect=[response(PAGE, html, "text/html"), response(FILE, PDF)]
            ) as get,
        ):
            result = collect_batch.collect("12-2026", json.loads(links))
        self.assertEqual([call.args[1] for call in get.call_args_list], [PAGE, FILE])
        self.assertEqual(result["status"], "buyer_docs_only")
        self.assertEqual(Path(result["files"][0]).read_bytes(), PDF)
        manifest = json.loads(next(self.folder.rglob("attachments-*.json")).read_text())
        self.assertEqual([item["status"] for item in manifest["attachments"]], ["saved", "skipped"])

    def test_unchanged_pdf_reuses_saved_copy(self):
        first = response(FILE, PDF)
        first.headers["ETag"] = '"v1"'
        with patch.object(
            public_pdf, "public_get", side_effect=[first, response(FILE, b"", status=304)]
        ) as get:
            saved = list(public_pdf.discover(FILE, self.folder, {}, self.notes.append))
            reused = list(public_pdf.discover(FILE, self.folder, {}, self.notes.append))
        self.assertEqual(get.call_args.args[2]["If-None-Match"], '"v1"')
        self.assertEqual(saved, reused)
        self.assertEqual(saved[0].read_bytes(), PDF)

    def test_html_in_place_of_attachment_needs_review(self):
        page = response(PAGE, b'<a href="/disciplinare.pdf">Instructions</a>', "text/html")
        blocked = response(FILE, b"<html>Sign in</html>", "text/html")
        with patch.object(public_pdf, "public_get", side_effect=[page, blocked]):
            self.assertEqual(list(public_pdf.discover(PAGE, self.folder, {}, self.notes.append)), [])
        manifest = json.loads(next(self.folder.glob("attachments-*.json")).read_text())
        self.assertEqual(manifest["attachments"][0]["status"], "review")
        self.assertFalse(list(self.folder.glob("*.pdf")))

    def test_zip_only_saves_selected_members(self):
        data = BytesIO()
        with ZipFile(data, "w") as bundle:
            bundle.writestr("capitolato.pdf", PDF)
            bundle.writestr("brochure.pdf", b"%PDF-1.4\nMarketing")
        url = "https://buyer.example/documentazione.zip"
        with patch.object(
            public_pdf, "public_get", return_value=response(url, data.getvalue(), "application/zip")
        ):
            paths = list(public_pdf.discover(url, self.folder, {}, self.notes.append))
        self.assertEqual([p.read_bytes() for p in paths], [PDF])

    def test_stop_on_ted_verification_request(self):
        with (
            patch.object(collect_batch, "DOCS_DIR", self.folder),
            patch.object(
                collect_batch, "try_download_pdf", return_value=(False, "Human verification required")
            ) as fetch,
        ):
            result = collect_batch.collect("12-2026", {})
        fetch.assert_called_once()
        self.assertEqual(result["status"], "needs_verification")

    def test_pending_batch_records_attempt_and_latest_revision(self):
        page = "https://piattaforma.asmecomm.it/gare/dettaglio.php?id=12"
        html = b"""
        <tr class="allegato"><a href="/allegati/open.php?id=1">disciplinare-rev.01.pdf</a></tr>
        <tr class="allegato"><a href="/allegati/open.php?id=2">disciplinare-rev.02.pdf</a></tr>
        """
        item = {"publication-number": "12-2026", "BT-15-Lot": [page]}
        raw = self.folder / "notice.json"
        raw.write_text(json.dumps({"notices": [item]}))
        with (
            patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"),
            patch.object(collect_batch, "DOCS_DIR", self.folder / "docs"),
            patch.object(collect_batch, "DATA_DIR", self.folder),
            patch.object(collect_batch.time, "sleep"),
            patch(
                "requests.get", side_effect=[response(page, html, "text/html"), response(FILE, PDF)]
            ) as get,
        ):
            with database(initialize=True) as db:
                ingest_ted.save_notice(db, item, raw, False)
            results = collect_batch.run_batch(limit=1, pending_only=True)
            self.assertTrue(get.call_args.args[0].endswith("id=2"))
            self.assertEqual([Path(path).name for path in results[0]["files"]], ["disciplinare-rev.02.pdf"])
            manifest = json.loads(next(self.folder.rglob("attachments-*.json")).read_text())
            self.assertEqual([row["status"] for row in manifest["attachments"]], ["skipped", "saved"])
            with database(read_only=True) as db:
                record = db.execute("SELECT result FROM collection_results").fetchone()
                self.assertEqual(json.loads(record[0]), results[0])
                self.assertEqual(collect_batch._select_tenders(db, 1, False, True), [])
