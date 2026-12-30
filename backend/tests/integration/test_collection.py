"""Run a small TED-to-buyer workflow without network access or the real database."""

import hashlib
import json
import threading
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from zipfile import ZipFile

import requests
from urllib3.exceptions import ProtocolError

from tender_ai.collector import batch, by_hand, crawler, file_choice, site_rules
from tender_ai.collector.portals import lazio
from tender_ai.database.connection import database
from tender_ai.ted import fetch_notices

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
        # Without robots.txt everything is allowed. Two tests below use real rules.
        no_rules = patch.object(site_rules, "load", return_value=RobotFileParser())
        no_rules.start().return_value.parse([])
        self.addCleanup(no_rules.stop)
        self.addCleanup(site_rules._RULES.clear)

    def test_a_site_that_hangs_up_is_visited_more_slowly(self):
        address = [(0, 0, 0, "", ("93.184.216.34", 443))]
        hung_up = requests.ConnectionError(ProtocolError("Connection aborted."))
        clock, starts = [100.0], []

        def sleep(seconds):
            clock[0] += seconds

        def visit(*answers):
            answers = iter(answers)

            def get(*_args, **_options):
                starts.append(clock[0])
                answer = next(answers)
                if isinstance(answer, Exception):
                    raise answer
                return answer

            session = requests.Session()
            with patch.object(session, "get", get), crawler.public_get(session, PAGE, {}) as reply:
                return reply.status_code

        with (
            patch.object(crawler, "_BUSY", {}),
            patch.object(crawler, "_SLOWED", {}),
            patch.object(crawler, "_SILENT", {}),
            patch.object(crawler, "_HUNG_UP", {}),
            patch.object(crawler.socket, "getaddrinfo", return_value=address),
            patch.object(crawler.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(crawler.time, "sleep", side_effect=sleep),
        ):
            self.assertEqual(visit(hung_up, response(PAGE, b"ok")), 200)
            self.assertEqual(starts, [100, 130])
            visit(response(PAGE, b"ok"))
            self.assertEqual(starts[-1], 134)
            # It hangs up again, so the time between two requests grows, up to a limit.
            for _ in range(crawler.HANG_UPS):
                with self.assertRaises(requests.ConnectionError):
                    visit(hung_up, hung_up)
            self.assertEqual(set(crawler._SLOWED.values()), {crawler.MAX_INTERVAL})
            asked = len(starts)
            with self.assertRaises(crawler.Unreachable):
                visit(response(PAGE, b"ok"))
            self.assertEqual(len(starts), asked)
            # Another problem, such as a bad certificate, is not tried again.
            crawler._SILENT.clear()
            with self.assertRaises(requests.exceptions.SSLError):
                visit(requests.exceptions.SSLError("bad certificate"))

    def test_only_web_ports_of_public_addresses_are_opened(self):
        def visit(url, ip="93.184.216.34"):
            session = requests.Session()
            with (
                patch.object(crawler.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (ip, 443))]),
                patch.object(session, "get", return_value=response(url, b"ok")),
                crawler.public_get(session, url, {}) as reply,
            ):
                return reply.status_code

        for port in ("", ":443", ":442", ":9191"):
            self.assertEqual(visit(f"https://buyer.example{port}/gara"), 200)
            for ip in ("127.0.0.1", "192.168.1.5", "169.254.169.254"):
                with self.assertRaisesRegex(ValueError, "not public"):
                    visit(f"https://buyer.example{port}/gara", ip)
        for port in (22, 5432, 8000):
            with self.assertRaisesRegex(ValueError, "Invalid"):
                visit(f"https://buyer.example:{port}/gara")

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
                    with crawler.public_get(session, url, {}) as reply:
                        return reply.status_code, get.call_count
                except requests.HTTPError as error:
                    return error.response.status_code, get.call_count

        with (
            patch.object(crawler, "_BUSY", {}),
            patch.object(crawler, "_SLOWED", {}),
            patch.object(crawler.socket, "getaddrinfo", return_value=address),
            patch.object(crawler.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(crawler.time, "sleep", side_effect=sleep),
        ):
            self.assertEqual(run([busy, response(PAGE, b"ok")]), (200, 2))
            self.assertEqual(clock[0], 107)
            # Another buyer on the same provider is slowed down too.
            self.assertEqual(run([response(PAGE, b"ok")], "https://two.provider.example/b"), (200, 1))
            self.assertEqual(clock[0], 107 + crawler.BUSY_INTERVAL)
            # It gives up after two more tries, or when the wait is too long.
            self.assertEqual(run([busy] * 3), (429, 3))
            busy.headers["Retry-After"] = "3600"
            self.assertEqual(run([busy]), (429, 1))

    def test_ted_searches_use_a_unique_order(self):
        # Sorting by date alone returns some notices twice and others never.
        source = Path(__file__).resolve().parents[2] / "tender_ai"
        for path in source.rglob("*.py"):
            self.assertNotIn("SORT BY publication-date", path.read_text(encoding="utf-8"), path.name)

    def test_notice_to_buyer_documents(self):
        notice = {"publication-number": "12-2026", "BT-15-Lot": [PAGE]}
        with patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"):
            with database(initialize=True) as db:
                self.assertEqual(fetch_notices.save_notice(db, notice, "raw.json", True), "12-2026")
                self.assertIsNone(fetch_notices.save_notice(db, notice, "raw.json", True))
            with database(read_only=True) as db:
                links, status = db.execute("SELECT doc_urls, download_status FROM tenders").fetchone()
                self.assertEqual(status, "batch_queued")
        html = (
            b'<a href="/norme_tecniche.php">Norme tecniche</a>'
            b'<a href="/disciplinare.pdf">Instructions</a><a href="/brochure.pdf">Brochure</a>'
        )
        with (
            patch.object(batch, "DOCS_DIR", self.folder),
            patch.object(
                crawler, "public_get", side_effect=[response(PAGE, html, "text/html"), response(FILE, PDF)]
            ) as get,
        ):
            result = batch.collect("12-2026", json.loads(links))
        self.assertEqual([call.args[1] for call in get.call_args_list], [PAGE, FILE])
        self.assertEqual(result["status"], "buyer_docs_only")
        self.assertEqual(Path(result["files"][0]).read_bytes(), PDF)
        manifest = json.loads(next(self.folder.rglob("attachments-*.json")).read_text())
        self.assertEqual([item["status"] for item in manifest["attachments"]], ["saved", "skipped"])

    def test_unpublished_tender_is_explained(self):
        body = b"<meta http-equiv='refresh' content='0;URL=/index.php' />"
        generic = "https://buyer.tuttogare.it/gare/dettaglio.php?codice=1"
        with patch.object(crawler, "public_get", return_value=response(generic, body, "text/html")):
            self.assertEqual(list(crawler.discover(generic, self.folder, {}, self.notes.append)), [])
        asmecomm = "https://piattaforma.asmecomm.it/gare/dettaglio.php?codice=1"
        with patch("requests.get", return_value=response(asmecomm, body, "text/html")):
            found = batch.download_documents(asmecomm, self.folder, {}, self.notes.append)
            self.assertEqual(list(found), [])
        self.assertEqual(self.notes, [file_choice.UNPUBLISHED] * 2)

    def test_unchanged_pdf_reuses_saved_copy(self):
        first = response(FILE, PDF)
        first.headers["ETag"] = '"v1"'
        with patch.object(crawler, "public_get", side_effect=[first, response(FILE, b"", status=304)]) as get:
            saved = list(crawler.discover(FILE, self.folder, {}, self.notes.append))
            reused = list(crawler.discover(FILE, self.folder, {}, self.notes.append))
        self.assertEqual(get.call_args.args[2]["If-None-Match"], '"v1"')
        self.assertEqual(saved, reused)
        self.assertEqual(saved[0].read_bytes(), PDF)

    def test_html_in_place_of_attachment_needs_review(self):
        page = response(PAGE, b'<a href="/disciplinare.pdf">Instructions</a>', "text/html")
        blocked = response(FILE, b"<html>Sign in</html>", "text/html")
        with patch.object(crawler, "public_get", side_effect=[page, blocked]):
            self.assertEqual(list(crawler.discover(PAGE, self.folder, {}, self.notes.append)), [])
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
            crawler, "public_get", return_value=response(url, data.getvalue(), "application/zip")
        ):
            paths = list(crawler.discover(url, self.folder, {}, self.notes.append))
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
                crawler,
                "public_get",
                side_effect=[response(FILE, PDF), response(FILE, b"%PDF-1.4\nTampered")],
            ) as get,
        ):
            saved = list(crawler.discover(page, self.folder, {}, self.notes.append))
        self.assertEqual(post.call_args.kwargs["json"]["idDoc"], "26975360")
        self.assertIn("Disciplinare%20%E2%80%93%20Lotto%201.pdf*pdf*", get.call_args_list[0].args[1])
        self.assertEqual([path.read_bytes() for path in saved], [PDF])
        manifest = json.loads(next(self.folder.glob("attachments-*.json")).read_text())
        self.assertEqual([item["status"] for item in manifest["attachments"]], ["saved", "review", "review"])
        self.assertEqual(manifest["attachments"][1]["reason"], "Buyer checksum mismatch")

    def test_browser_check_is_reported(self):
        page = "https://buyer.example/PortaleAppalti/it/procedure/codice/G1"
        with patch.object(crawler, "public_get", return_value=response(page, b"", "text/html", 202)):
            self.assertEqual(list(crawler.discover(page, self.folder, {}, self.notes.append)), [])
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
                self.assertEqual(file_choice.selection(name)[0], "selected")
        self.assertEqual(file_choice.selection("Informativa privacy.pdf")[0], "review")

    def test_import_documents_downloaded_by_hand(self):
        downloads = self.folder / "downloads"
        downloads.mkdir()
        (downloads / "Disciplinare.pdf").write_bytes(PDF)
        (downloads / "error.pdf").write_bytes(b"<html>Blocked</html>")
        with (
            patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"),
            patch.object(by_hand, "DOCS_DIR", self.folder / "docs"),
        ):
            with database(initialize=True) as db:
                fetch_notices.save_notice(
                    db, {"publication-number": "12-2026", "BT-15-Lot": [PAGE]}, "raw.json", True
                )
            self.assertEqual([(row[0], row[2]) for row in by_hand.missing()], [("12-2026", PAGE)])
            saved = by_hand.import_documents("12-2026", [downloads], self.notes.append)
            again = by_hand.import_documents("12-2026", [downloads], self.notes.append)
            self.assertEqual(by_hand.missing(), [])
            with self.assertRaises(ValueError):
                by_hand.import_documents("99-2026", [downloads], self.notes.append)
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
                crawler, "public_get", return_value=response(FILE, data.getvalue(), "application/zip")
            ) as get,
        ):
            first = list(crawler.discover(page, self.folder, {}, self.notes.append))
            second = list(crawler.discover(page, self.folder, {}, self.notes.append))
            self.assertEqual(get.call_count, 1)
            self.assertEqual([p.read_bytes() for p in first], [PDF])
            self.assertEqual(first, second)
            # A missing file must be fetched again.
            first[0].unlink()
            list(crawler.discover(page, self.folder, {}, self.notes.append))
            self.assertEqual(get.call_count, 2)

    def test_lazio_feed_failure_needs_review(self):
        page = (
            "https://centraleacquisti.regione.lazio.it/x/dettaglio-bando?tipo_doc=BANDO_GARA_PORTALE&id_doc=1"
        )
        with patch.object(
            requests.Session, "post", return_value=response(lazio.FEED, b"<html>Errore</html>", "text/html")
        ):
            self.assertEqual(list(crawler.discover(page, self.folder, {}, self.notes.append)), [])
        self.assertTrue(self.notes[0].startswith("Needs review: could not read the Lazio attachment feed"))

    def test_stop_on_ted_verification_request(self):
        with (
            patch.object(batch, "DOCS_DIR", self.folder),
            patch.object(
                batch, "try_download_pdf", return_value=(False, "Human verification required")
            ) as fetch,
        ):
            result = batch.collect("12-2026", {})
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
            patch.object(batch, "DOCS_DIR", self.folder / "docs"),
            patch.object(batch, "DATA_DIR", self.folder),
            patch.object(batch.time, "sleep"),
            patch(
                "requests.get", side_effect=[response(page, html, "text/html"), response(FILE, PDF)]
            ) as get,
        ):
            with database(initialize=True) as db:
                fetch_notices.save_notice(db, item, raw, False)
            results = batch.run_batch(limit=1, pending_only=True)
            self.assertTrue(get.call_args.args[0].endswith("id=2"))
            self.assertEqual([Path(path).name for path in results[0]["files"]], ["disciplinare-rev.02.pdf"])
            manifest = json.loads(next(self.folder.rglob("attachments-*.json")).read_text())
            self.assertEqual([row["status"] for row in manifest["attachments"]], ["skipped", "saved"])
            with database(read_only=True) as db:
                record = db.execute("SELECT result FROM collection_results").fetchone()
                self.assertEqual(json.loads(record[0]), results[0])
                self.assertEqual(batch._select_tenders(db, 1, False, True), [])

    def test_several_providers_at_once_but_one_visit_each(self):
        links = [f"https://buyer{number}.first.example/x" for number in range(4)]
        links += ["https://www.second.example/x", "https://www.third.example/x"]
        rows = [(f"{i}-2026", json.dumps({"buyer_pages": [url]}), None) for i, url in enumerate(links)]
        together = threading.Barrier(3, timeout=10)
        active, most, overlap = {}, [0], []
        guard = threading.Lock()

        def visit(tid, stored, _notice):
            site = crawler.provider(urlsplit(stored["buyer_pages"][0]).hostname)
            with guard:
                active[site] = active.get(site, 0) + 1
                overlap.append(active[site])
                most[0] = max(most[0], sum(active.values()))
            if tid in ("0-2026", "4-2026", "5-2026"):
                together.wait()  # Passes only when three providers are visited at the same time.
            with guard:
                active[site] -= 1
            if tid == "1-2026":
                raise RuntimeError("broken page")
            return {"tender": tid}

        with patch.object(batch.time, "sleep"), self.assertLogs(batch.logger, "WARNING"):
            found = dict(batch.collect_many(rows, visit))
        self.assertEqual((most[0], set(overlap)), (3, {1}))
        self.assertEqual(len(found), 6)
        self.assertIsNone(found["1-2026"])
        self.assertEqual(found["3-2026"], {"tender": "3-2026"})
        self.assertEqual(list(batch.collect_many([], visit)), [])
        # The ones that matter most go first, also before other tenders of their provider.
        with patch.object(batch, "SITES_AT_ONCE", 1):
            chosen = rows[-1][0]
            found = list(batch.collect_many(rows, lambda tid, *_: tid, first={chosen}))
        self.assertEqual(found[0], (chosen, chosen))
        # When the time is over, visits that run are finished and no new one starts.
        clock = iter([0, 0, *[100] * 50])
        with patch.object(batch.time, "monotonic", lambda: next(clock)):
            self.assertLess(len(list(batch.collect_many(rows, lambda tid, *_: tid, limit=10))), len(rows))
        broken = [("9-2026", json.dumps({"buyer_pages": ["https://[broken"]}), None)]
        self.assertEqual(list(batch.collect_many(broken, lambda tid, *_: tid)), [("9-2026", "9-2026")])

    def test_second_links_also_wait_for_their_provider(self):
        started, release, order = threading.Event(), threading.Event(), []

        def discover(url, *_args):
            order.append(url)
            if url.endswith("/slow"):
                started.set()
                release.wait(10)
            return []

        def run(name, *urls):
            batch.collect(name, {"buyer_pages": list(urls)})

        with (
            patch.object(batch, "discover", discover),
            patch.object(batch, "DOCS_DIR", self.folder),
            patch.object(batch, "try_download_pdf", return_value=(False, "unavailable")),
        ):
            first = threading.Thread(target=run, args=("1-2026", "https://a.shared.example/slow"))
            second = threading.Thread(
                target=run, args=("2-2026", "https://other.test/x", "https://b.shared.example/fast")
            )
            first.start()
            started.wait(10)
            second.start()
            second.join(0.3)
            self.assertEqual(order, ["https://a.shared.example/slow", "https://other.test/x"])
            release.set()
            first.join(10)
            second.join(10)
        self.assertEqual(order[-1], "https://b.shared.example/fast")
