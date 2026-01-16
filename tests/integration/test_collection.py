"""Run a small TED-to-buyer workflow without network access or the real database."""

import hashlib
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
from tender_ai.downloader import bid_files, collect_batch, import_docs, public_pdf
from tender_ai.downloader.portals import lazio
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

    def test_too_many_requests_waits_and_slows_the_provider(self):
        busy = response(PAGE, b"", status=429)
        busy.headers["Retry-After"] = "7"
        address = [(0, 0, 0, "", ("93.184.216.34", 443))]
        clock = [100.0]

        def sleep(seconds):
            clock[0] += seconds

        def run(answers, url="https://one.provider.example/a"):
            session = requests.Session()
            with patch.object(session, "get", side_effect=answers) as get:
                try:
                    with public_pdf.public_get(session, url, {}) as reply:
                        return reply.status_code, get.call_count
                except requests.HTTPError as error:
                    return error.response.status_code, get.call_count

        with (
            patch.object(public_pdf, "_BUSY", {}),
            patch.object(public_pdf.socket, "getaddrinfo", return_value=address),
            patch.object(public_pdf.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(public_pdf.time, "sleep", side_effect=sleep),
        ):
            self.assertEqual(run([busy, response(PAGE, b"ok")]), (200, 2))
            self.assertEqual(clock[0], 107)
            # Another buyer on the same provider is slowed down too.
            self.assertEqual(run([response(PAGE, b"ok")], "https://two.provider.example/b"), (200, 1))
            self.assertEqual(clock[0], 107 + public_pdf.BUSY_INTERVAL)
            # It gives up after two more tries, or when the wait is too long.
            self.assertEqual(run([busy] * 3), (429, 3))
            busy.headers["Retry-After"] = "3600"
            self.assertEqual(run([busy]), (429, 1))

    def test_ted_searches_use_a_unique_order(self):
        # Sorting by date alone returns some notices twice and others never.
        source = Path(__file__).resolve().parents[2] / "src/tender_ai"
        for path in source.rglob("*.py"):
            self.assertNotIn("SORT BY publication-date", path.read_text(encoding="utf-8"), path.name)

    def test_notice_to_buyer_documents(self):
        notice = {"publication-number": "12-2026", "BT-15-Lot": [PAGE]}
        with patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"):
            with database(initialize=True) as db:
                self.assertEqual(ingest_ted.save_notice(db, notice, "raw.json", True), "12-2026")
                self.assertIsNone(ingest_ted.save_notice(db, notice, "raw.json", True))
            with database(read_only=True) as db:
                links, status = db.execute("SELECT doc_urls, download_status FROM tenders").fetchone()
                self.assertEqual(status, "batch_queued")
        html = (
            b'<a href="/norme_tecniche.php">Norme tecniche</a>'
            b'<a href="/disciplinare.pdf">Instructions</a><a href="/brochure.pdf">Brochure</a>'
        )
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

    def test_working_sites_filters_notices_before_saving(self):
        links = {
            "1-2026": "https://buyer.tuttogare.it/gare/dettaglio.php?codice=1",
            "2-2026": "https://buyer.example/PortaleAppalti/it/procedure/codice/G1",
            "3-2026": "https://buyer.acquistitelematici.it/tender/3",
            "4-2026": "https://www.empulia.it.attacker.example/x",
        }
        notices = [{"publication-number": key, "BT-15-Lot": [link]} for key, link in links.items()]
        reply = response("https://api.example", json.dumps({"notices": notices}).encode(), "application/json")
        with (
            patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"),
            patch.object(ingest_ted, "RAW_DIR", self.folder / "raw"),
            patch("requests.post", return_value=reply) as post,
        ):
            with database(initialize=True) as db:
                ids = collect_batch._select_tenders(db, 5, False, False, True)
            with database(read_only=True) as db:
                stored = [row[0] for row in db.execute("SELECT tender_id FROM tenders ORDER BY 1")]
        self.assertEqual(ids, ["1-2026", "3-2026"])
        self.assertEqual(stored, ids)
        self.assertIn("publication-date <=", post.call_args.kwargs["json"]["query"])

    def test_unpublished_tender_is_explained(self):
        body = b"<meta http-equiv='refresh' content='0;URL=/index.php' />"
        generic = "https://buyer.tuttogare.it/gare/dettaglio.php?codice=1"
        with patch.object(public_pdf, "public_get", return_value=response(generic, body, "text/html")):
            self.assertEqual(list(public_pdf.discover(generic, self.folder, {}, self.notes.append)), [])
        asmecomm = "https://piattaforma.asmecomm.it/gare/dettaglio.php?codice=1"
        with patch("requests.get", return_value=response(asmecomm, body, "text/html")):
            found = collect_batch.download_documents(asmecomm, self.folder, {}, self.notes.append)
            self.assertEqual(list(found), [])
        self.assertEqual(self.notes, [bid_files.UNPUBLISHED] * 2)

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

    def test_lazio_feed_lists_and_verifies_attachments(self):
        page = (
            "https://centraleacquisti.regione.lazio.it/bandi-e-strumenti-di-acquisto/"
            "dettaglio-bando?tipo_doc=BANDO_GARA_PORTALE&id_doc=26975360"
        )

        def stored(name, content):
            checksum = hashlib.sha256(content).hexdigest().upper()
            return {
                "TECNICAL_VALUE": f"{name}*pdf*{len(content)}*ab12_2026*SHA256*{checksum}*2026-12-10T11:16:29"
            }

        rows = [
            {"ALLEGATO": stored("Disciplinare – Lotto 1.pdf", PDF)},
            {"ALLEGATO": stored("Capitolato.pdf", b"%PDF-1.4\nOriginal")},
            {"ALLEGATO": stored("2226 dell'1-12-2026.pdf", b"%PDF-1.4\nOther")},
        ]
        feed = {"xmlresp": {"output": {"DOCUMENTAZIONE": rows, "LISTA_PUBBLICAZIONI": rows[0]}}}
        with (
            patch.object(
                requests.Session,
                "post",
                return_value=response(lazio.FEED, json.dumps(feed).encode(), "application/json"),
            ) as post,
            patch.object(
                public_pdf,
                "public_get",
                side_effect=[response(FILE, PDF), response(FILE, b"%PDF-1.4\nTampered")],
            ) as get,
        ):
            saved = list(public_pdf.discover(page, self.folder, {}, self.notes.append))
        self.assertEqual(post.call_args.kwargs["json"]["idDoc"], "26975360")
        self.assertIn("Disciplinare%20%E2%80%93%20Lotto%201.pdf*pdf*", get.call_args_list[0].args[1])
        self.assertEqual([path.read_bytes() for path in saved], [PDF])
        manifest = json.loads(next(self.folder.glob("attachments-*.json")).read_text())
        self.assertEqual([item["status"] for item in manifest["attachments"]], ["saved", "review", "review"])
        self.assertEqual(manifest["attachments"][1]["reason"], "Buyer checksum mismatch")

    def test_portal_rules_are_followed(self):
        page = "https://buyer.example/PortaleAppalti/it/procedure/codice/G1"
        rules = b"User-agent: *\nDisallow: /\n\nUser-agent: googlebot\nAllow: /\n"
        robots = response("https://buyer.example/robots.txt", rules, "text/plain")
        with patch.object(public_pdf, "public_get", return_value=robots) as get:
            headers = {"User-Agent": "TenderResearchBot/0.1"}
            self.assertEqual(list(public_pdf.discover(page, self.folder, headers, self.notes.append)), [])
        get.assert_called_once()
        self.assertIn("asks automated tools not to use this page", self.notes[0])

    def test_browser_check_is_reported(self):
        page = "https://buyer.example/PortaleAppalti/it/procedure/codice/G1"
        robots = response("https://buyer.example/robots.txt", b"<html>Errore</html>", "text/html")
        with patch.object(
            public_pdf, "public_get", side_effect=[robots, response(page, b"", "text/html", 202)]
        ):
            self.assertEqual(list(public_pdf.discover(page, self.folder, {}, self.notes.append)), [])
        self.assertIn("requires a browser check", self.notes[0])

    def test_specification_names_are_selected(self):
        for name in (
            "All. 2 - CSA.pdf",
            "Schema Accordo Quadro.pdf",
            "All. 2.1- Requisiti minimi lotto 1.pdf",
            "Allegato A – Caratteristiche tecniche minime.pdf",
            "SOSPENSIONE LEGIONELLA.pdf",
            "allegato-f-patto-dintegrit-vers.-2-del-16.11.2026.docx",
            "allegato-i-condizioni-generali-di-contratto-ipzs-vers.-5-del-01.12.2026.pdf",
            "allegato-h-contratto-di-avvalimento-vers.-3-del-16.11.2026.docx",
            "comunicazione di ripristino gara -signed.pdf",
        ):
            with self.subTest(name=name):
                self.assertEqual(bid_files.selection(name)[0], "selected")
        self.assertEqual(bid_files.selection("Informativa privacy.pdf")[0], "review")

    def test_import_documents_downloaded_by_hand(self):
        downloads = self.folder / "downloads"
        downloads.mkdir()
        (downloads / "Disciplinare.pdf").write_bytes(PDF)
        (downloads / "error.pdf").write_bytes(b"<html>Blocked</html>")
        with (
            patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"),
            patch.object(import_docs, "DOCS_DIR", self.folder / "docs"),
        ):
            with database(initialize=True) as db:
                ingest_ted.save_notice(
                    db, {"publication-number": "12-2026", "BT-15-Lot": [PAGE]}, "raw.json", True
                )
            self.assertEqual([(row[0], row[2]) for row in import_docs.missing()], [("12-2026", PAGE)])
            saved = import_docs.import_documents("12-2026", [downloads], self.notes.append)
            again = import_docs.import_documents("12-2026", [downloads], self.notes.append)
            self.assertEqual(import_docs.missing(), [])
            with self.assertRaises(ValueError):
                import_docs.import_documents("99-2026", [downloads], self.notes.append)
        self.assertEqual([path.name for path in saved], ["manual-Disciplinare.pdf"])
        self.assertEqual(saved, again)
        self.assertIn("not a complete PDF", self.notes[0])

    def test_verified_package_is_not_downloaded_twice(self):
        data = BytesIO()
        with ZipFile(data, "w") as bundle:
            bundle.writestr("capitolato.pdf", PDF)
        checksum = hashlib.sha256(data.getvalue()).hexdigest().upper()
        value = f"Documentazione di gara.zip*zip*9*ab12_2026*SHA256*{checksum}*2026-12-10T11:16:29"
        feed = json.dumps({"xmlresp": {"TECNICAL_VALUE": value}}).encode()
        page = (
            "https://centraleacquisti.regione.lazio.it/x/dettaglio-bando?tipo_doc=BANDO_GARA_PORTALE&id_doc=1"
        )
        with (
            patch.object(
                requests.Session, "post", side_effect=lambda *a, **k: response(lazio.FEED, feed, "text/json")
            ),
            patch.object(
                public_pdf, "public_get", return_value=response(FILE, data.getvalue(), "application/zip")
            ) as get,
        ):
            first = list(public_pdf.discover(page, self.folder, {}, self.notes.append))
            second = list(public_pdf.discover(page, self.folder, {}, self.notes.append))
            self.assertEqual(get.call_count, 1)
            self.assertEqual([p.read_bytes() for p in first], [PDF])
            self.assertEqual(first, second)
            # A missing file must be fetched again.
            first[0].unlink()
            list(public_pdf.discover(page, self.folder, {}, self.notes.append))
            self.assertEqual(get.call_count, 2)

    def test_lazio_feed_failure_needs_review(self):
        page = (
            "https://centraleacquisti.regione.lazio.it/x/dettaglio-bando?tipo_doc=BANDO_GARA_PORTALE&id_doc=1"
        )
        with patch.object(
            requests.Session, "post", return_value=response(lazio.FEED, b"<html>Errore</html>", "text/html")
        ):
            self.assertEqual(list(public_pdf.discover(page, self.folder, {}, self.notes.append)), [])
        self.assertTrue(self.notes[0].startswith("Needs review: could not read the Lazio attachment feed"))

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
