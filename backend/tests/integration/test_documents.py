"""Adding documents by hand, reading them and running the daily update."""

import io
import json
import os
import subprocess
import sys
import threading
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from tender_ai.api.app import create_app
from tender_ai.collector import batch, by_hand
from tender_ai.collector.file_choice import clean_name, readable_name
from tender_ai.database.connection import database
from tender_ai.database.notices import add_files, added_at, create_table, rome_now
from tender_ai.documents.document_text import Page
from tender_ai.services import alerts, daily_update, reading, runs, schedule

BYTES = {"Content-Type": "application/octet-stream"}
CLAUSE = (
    "Il fatturato globale minimo richiesto nel triennio precedente è pari ad "
    "euro 300.000,00 IVA esclusa, come indicato nel presente disciplinare di gara."
)


def fake_extract(path):
    text = Path(path).read_bytes().decode(errors="replace")
    if "broken" in text:
        raise ValueError("damaged file")
    return [Page(1, text.removeprefix("%PDF-"), "text")]


def package(**files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, content in files.items():
            bundle.writestr(name.replace("__", "/").replace("_pdf", ".pdf"), content)
    return buffer.getvalue()


class DocumentCase(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.reader = reading.Reader()
        self.addCleanup(self.reader._pool.shutdown)  # Finish before the folder is removed.
        for target, name, value in (
            ("tender_ai.database.connection", "DB_PATH", self.folder / "test.db"),
            ("tender_ai.collector.by_hand", "DOCS_DIR", self.folder / "docs"),
            ("tender_ai.services.daily_update.market", "update", lambda *_: {}),
            ("tender_ai.services.reading", "extract_pages", fake_extract),
            ("tender_ai.services.reading", "reader", self.reader),
            ("tender_ai.services.runs", "LOCK", self.folder / "refresh.lock"),
            ("tender_ai.services.runs", "LOG", self.folder / "refresh.log"),
        ):
            patcher = patch(f"{target}.{name}", value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(create_app())
        self.summary = self.folder / "docs" / "1-2026" / "ted-notice.txt"
        self.summary.parent.mkdir(parents=True)
        self.summary.write_text("Summary of the notice")
        now = datetime.now(timezone.utc)
        self.add_tender("1-2026", now, [str(self.summary)])

    def add_tender(self, tender_id, saved, paths=()):
        with database(initialize=True) as db:
            db.execute(
                "INSERT INTO tenders (tender_id, source, title, raw_path, local_paths) VALUES (?, 'ted', ?, ?, ?)",
                (
                    tender_id,
                    f"Tender {tender_id}",
                    f"data/raw/ted/{saved:%Y%m%dT%H%M%S%fZ}/page_1.json",
                    json.dumps(list(paths)),
                ),
            )

    def upload(self, name, content, tender_id="1-2026", headers=BYTES):
        return self.client.post(
            f"/tenders/{tender_id}/documents", params={"name": name}, content=content, headers=headers
        )

    def wait(self):
        """Let the background reader finish its queue."""
        self.reader._pool.submit(lambda: None).result(timeout=10)

    def tender(self):
        return self.client.get("/tenders/1-2026").json()

    def paths(self):
        with database() as db:
            return json.loads(db.execute("SELECT local_paths FROM tenders").fetchone()[0])


class UploadTests(DocumentCase):
    def test_uploaded_file_is_read_and_replaces_the_summary(self):
        response = self.upload("Disciplinare di gara.pdf", b"%PDF-" + CLAUSE.encode())
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json(), {"saved": ["Disciplinare di gara.pdf"], "notes": []})
        self.wait()
        tender = self.tender()
        self.assertEqual([file["label"] for file in tender["documents"]], ["Disciplinare di gara.pdf"])
        self.assertEqual((tender["reading"], tender["unread_documents"]), (False, 0))
        self.assertTrue(tender["documents"][0]["added_by_hand"])
        self.assertEqual(tender["eligibility"][0]["source"], "Disciplinare di gara.pdf")

    def test_second_file_does_not_read_the_first_again(self):
        self.upload("one.pdf", b"%PDF-first")
        self.wait()
        with patch("tender_ai.services.reading.extract_pages", side_effect=fake_extract) as extract:
            self.upload("two.pdf", b"%PDF-second")
            self.wait()
        self.assertEqual([readable_name(call.args[0]) for call in extract.call_args_list], ["two.pdf"])
        self.assertEqual([file["pages"] for file in self.tender()["documents"]], [1, 1])

    def test_questions_do_not_read_uploads_again(self):
        self.upload("one.pdf", b"%PDF-first")
        self.wait()
        from tender_ai.rag import ask

        with patch.object(ask, "index_pages") as again, database() as db:
            ask.ensure_pages(db, "1-2026", json.dumps(self.paths()))
        again.assert_not_called()

    def test_damaged_file_is_explained_and_not_kept(self):
        self.upload("good.pdf", b"%PDF-fine")
        self.upload("bad.pdf", b"%PDF-broken")
        self.wait()
        tender = self.tender()
        self.assertEqual([file["label"] for file in tender["documents"]], ["good.pdf"])
        self.assertIn("bad.pdf could not be opened", tender["reading_problems"][0])
        self.assertEqual(len(list(self.summary.parent.glob("manual-*"))), 1)

    def test_package_keeps_names_and_reports_what_was_left_out(self):
        content = package(
            Gara__Disciplinare_pdf=b"%PDF-a", Altro__Disciplinare_pdf=b"%PDF-b", foto_pdf=b"%PDF-c"
        )
        response = self.upload("Documentazione.zip", content)
        self.assertEqual(response.json()["saved"], ["Disciplinare.pdf", "Disciplinare.pdf"])
        self.assertIn("foto.pdf", response.json()["notes"][0])
        again = self.upload("Documentazione.zip", content)
        self.assertEqual(again.status_code, 201)
        self.assertEqual(len(self.paths()), 2)

    def test_wrong_uploads_are_refused(self):
        cases = (
            ("page.pdf", b"<html>login</html>", 422, "not a complete PDF"),
            ("setup.exe", b"MZ", 422, "not supported"),
            ("noname", b"x", 422, "not supported"),
            ("empty.pdf", b"", 422, "is empty"),
            ("broken.zip", b"PK nothing", 422, "not a zip"),
        )
        for name, content, status, message in cases:
            with self.subTest(name=name):
                response = self.upload(name, content)
                self.assertEqual(response.status_code, status)
                self.assertIn(message, response.json()["detail"])
        self.assertEqual(self.upload("a.pdf", b"%PDF-", tender_id="none").status_code, 404)
        self.assertFalse((self.folder / "docs" / "none").exists())
        with patch("tender_ai.api.routes.documents.MAX_UPLOAD", 10):
            self.assertEqual(self.upload("a.pdf", b"%PDF-" + b"x" * 20).status_code, 413)
        self.assertEqual(self.paths(), [str(self.summary)])

    def test_other_websites_cannot_change_data(self):
        plain = {"Content-Type": "text/plain"}
        self.assertEqual(self.upload("a.pdf", b"%PDF-a", headers=plain).status_code, 415)
        for path in ("/updates/run", "/tenders/1-2026/documents/read"):
            self.assertEqual(self.client.post(path, content="{}", headers=plain).status_code, 415)

    def test_names_cannot_leave_the_folder(self):
        for name in ("../../evil.pdf", "..\\..\\evil.pdf", "/etc/evil.pdf"):
            self.assertEqual(self.upload(name, b"%PDF-a").json()["saved"], ["evil.pdf"])
        self.assertEqual({Path(path).parent for path in self.paths()}, {self.summary.parent})
        long = clean_name("è" * 300 + ".pdf")
        self.assertTrue(long.endswith(".pdf") and len(long.encode()) < 200)
        self.assertEqual(clean_name("a\x00b:c?.pdf"), "a_b_c_.pdf")

    def test_only_added_files_can_be_removed(self):
        self.upload("one.pdf", b"%PDF-first")
        self.wait()
        collected = self.summary.parent / "buyer-1.pdf"
        collected.write_bytes(b"%PDF-x")
        with database() as db:
            add_files(db, "1-2026", [str(collected)])
        for name in ("buyer-1.pdf", "missing.pdf", "..%2F..%2Ftest.db"):
            self.assertEqual(self.client.delete(f"/tenders/1-2026/documents/{name}").status_code, 404)
        self.assertEqual(self.client.delete("/tenders/1-2026/documents/manual-one.pdf").status_code, 204)
        self.assertEqual(self.paths(), [str(collected)])
        self.assertFalse((self.summary.parent / "manual-one.pdf").exists())
        with database() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM document_pages").fetchone()[0], 0)

    def test_removing_the_last_file_brings_the_summary_back(self):
        self.upload("one.pdf", b"%PDF-first")
        self.wait()
        self.client.delete("/tenders/1-2026/documents/manual-one.pdf")
        self.assertEqual(self.paths(), [str(self.summary)])

    def test_upload_during_collection_is_not_lost(self):
        def collect(tid, _links, _context):
            by_hand.import_documents(tid, [upload], lambda _note: None)
            return dict(status="buyer_docs_only", files=["buyer-2.pdf"], notice_pdf=None, domains=[])

        upload = self.folder / "mine.pdf"
        upload.write_bytes(b"%PDF-mine")
        with database() as db:
            db.execute("UPDATE tenders SET download_status='pending', doc_urls='{}'")
        with (
            patch.object(batch, "collect", collect),
            patch.object(batch, "notice_context", return_value={}),
            patch.object(batch, "DATA_DIR", self.folder),
            patch("time.sleep"),
        ):
            batch.run_batch(1, pending_only=True)
        self.assertEqual([Path(path).name for path in self.paths()], ["manual-mine.pdf", "buyer-2.pdf"])


class UpdateTests(DocumentCase):
    def add_details(self, tender_id, *deadlines):
        steps = [
            {"deadline": deadline, "notice": tender_id, "published": published, "reason": ""}
            for deadline, published in deadlines
        ]
        with database(initialize=True) as db:
            create_table(db)
            notice = {
                "notice-title": {"ita": tender_id},
                "publication-number": tender_id,
                "deadline-receipt-tender-date-lot": [deadlines[-1][0][:10]],
            }
            db.execute(
                "INSERT INTO notice_details VALUES (?, ?, ?, ?, '')",
                (tender_id, tender_id, json.dumps(notice), json.dumps(steps)),
            )

    def test_added_at_uses_italian_time(self):
        self.assertEqual(added_at("data/raw/ted/20261224T233000123456Z/page_1.json"), "2026-12-25 00:30")
        self.assertIsNone(added_at("raw.json"))
        self.assertIsNone(added_at(None))

    def test_recent_changes(self):
        self.add_tender("2-2026", datetime.now(timezone.utc) - timedelta(days=5))
        self.add_tender("3-2026", datetime.now(timezone.utc))
        today = rome_now()[:10]
        later = (date.today() + timedelta(days=20)).isoformat() + " 12:00"
        old = (date.today() - timedelta(days=30)).isoformat()
        self.add_details("1-2026", ("2026-01-01 12:00", old), (later, today))
        self.add_details("2-2026", ("2026-01-01 12:00", old), (later, old))
        self.add_details("3-2026", ("2026-01-02 12:00", old), ("2026-01-01 12:00", today))
        recent = self.client.get("/updates?days=1").json()
        # The third tender is already closed.
        self.assertEqual((recent["added"], recent["running"], recent["last_run"]), (1, False, None))
        self.assertEqual([item["tender_id"] for item in recent["moved"]], ["1-2026"])
        self.assertEqual(recent["moved"][0]["after"], later)
        self.assertEqual(self.client.get("/updates?days=7").json()["added"], 2)
        listed = self.client.get(f"/tenders?added_since={today}").json()
        self.assertEqual({item["tender_id"] for item in listed["items"]}, {"1-2026", "3-2026"})
        self.assertEqual(self.client.get("/updates?days=0").status_code, 422)

    def test_one_failed_step_does_not_stop_the_update(self):
        with (
            patch.object(daily_update, "add_notices", side_effect=ValueError("TED is down")),
            patch.object(daily_update.anac, "update", return_value={"new": ["CIG1"], "moved": []}),
            patch.object(daily_update, "refresh_notices", return_value=["1-2026 — moved"]),
            patch.object(
                daily_update, "run_batch", return_value=[{"tender_id": "1-2026", "changed": ["a.pdf"]}]
            ),
            patch.object(daily_update, "coverage", side_effect=RuntimeError("unexpected")),
            self.assertLogs(daily_update.logger, "ERROR"),
        ):
            daily_update.refresh()
        last = self.client.get("/updates").json()["last_run"]
        self.assertEqual((last["added"], last["moved"], last["documents"]), (1, 1, 1))
        self.assertEqual(len(last["problems"]), 2)
        self.assertIn("Looking for new tenders", last["problems"][0])
        with database() as db:
            self.assertEqual(
                db.execute("SELECT text FROM document_pages").fetchall(), [("Summary of the notice",)]
            )

    def test_update_waits_for_the_network(self):
        offline = daily_update.requests.ConnectionError()
        with patch("time.sleep") as pause:
            with patch.object(daily_update.requests, "get", side_effect=[offline, offline, "any answer"]):
                self.assertTrue(daily_update.wait_for_network())
            self.assertEqual(pause.call_count, 2)
            with (
                patch.object(daily_update.requests, "get", side_effect=offline),
                self.assertLogs(daily_update.logger, "WARNING"),
            ):
                self.assertFalse(daily_update.wait_for_network(tries=3))

    def test_retry_visits_tenders_without_files_that_a_visit_can_help(self):
        file = self.summary.parent / "buyer-1.pdf"
        closed = "Needs review: buyer.example asks automated tools not to use this page"
        answers = [([], ["nothing yet"]), ([str(file)], []), ([str(file)], [])]

        def collect(*_args):
            files, notes = answers.pop(0)
            file.write_bytes(b"%PDF-new")
            return dict(
                status="review_required",
                files=files,
                notice_pdf=None,
                domains=[],
                details=notes,
                tender_id="1",
            )

        def retry():
            return [result["changed"] for result in batch.run_batch(1, retry=True)]

        with database(initialize=True) as db:
            db.execute("UPDATE tenders SET doc_urls='{}'")
            first = json.dumps(dict(details=[closed]))
            db.execute("INSERT INTO collection_results VALUES ('1', '1-2026', ?)", (first,))
        with (
            patch.object(batch, "collect", collect),
            patch.object(batch, "DATA_DIR", self.folder),
        ):
            # A person has to visit a site that refuses tools.
            self.assertEqual(retry(), [])
            # A silent site rests for some days.
            silent = json.dumps(
                dict(details=["Needs review: buyer.example does not answer from this computer"])
            )
            now = datetime.now(timezone.utc)
            with database() as db:
                for days, rests in ((1, True), (4, False)):
                    stamp = (now - timedelta(days=days)).strftime("%Y%m%dT%H%M%S%fZ")
                    db.execute("UPDATE collection_results SET result = ?, batch_id = ?", (silent, stamp))
                    self.assertEqual(batch._select_tenders(db, 1, True, False), [] if rests else ["1-2026"])
            with database() as db:
                db.execute("UPDATE collection_results SET result='{}'")
            self.assertEqual(retry(), [[]])
            self.assertEqual(retry(), [[str(file)]])
            # It has files now, so the normal check for changes takes over.
            self.assertEqual(retry(), [])

    def test_missing_documents_are_listed_with_the_reason(self):
        notes = {
            "2-2026": "Needs review: buyer.example asks automated tools not to use this page",
            "3-2026": "Needs review: https://b.example: start.example does not answer from this computer",
        }
        links = json.dumps({"buyer_pages": ["https://buyer.example/tender/1"]})
        with database(initialize=True) as db:
            db.execute("UPDATE tenders SET doc_urls=?", (links,))
            for tid, note in notes.items():
                db.execute(
                    "INSERT INTO tenders (tender_id, source, title, doc_urls) VALUES (?, 'TED', 'x', ?)",
                    (tid, links),
                )
                db.execute(
                    "INSERT INTO collection_results VALUES ('1', ?, ?)",
                    (tid, json.dumps({"details": [note]})),
                )
            db.execute("INSERT INTO tenders (tender_id, source, title) VALUES ('4-2026', 'TED', 'x')")
        everything = self.client.get("/missing").json()
        kinds = {item["tender_id"]: item["kind"] for item in everything["items"]}
        self.assertEqual(
            kinds, {"1-2026": "not_visited", "2-2026": "rules", "3-2026": "no_answer", "4-2026": "no_link"}
        )
        self.assertEqual(everything["counts"], {"person": 3, "update": 1})
        self.assertEqual(everything["items"][0]["page"], "https://buyer.example/tender/1")
        self.client.put("/bids/4-2026", json={"status": "preparing"})
        mine = self.client.get("/missing?group=person").json()
        self.assertEqual([item["tender_id"] for item in mine["items"]], ["4-2026", "2-2026", "3-2026"])
        self.assertEqual(self.client.get("/tenders/2-2026").json()["missing"], "rules")
        with database() as db:
            add_files(db, "2-2026", [str(self.folder / "buyer-1.pdf")])
        self.assertIsNone(self.client.get("/tenders/2-2026").json()["missing"])
        self.assertEqual(self.client.get("/missing?group=person").json()["total"], 2)

    def test_changed_file_is_read_again(self):
        file = self.summary.parent / "buyer-1.pdf"
        file.write_bytes(b"%PDF-old")
        with database() as db:
            add_files(db, "1-2026", [str(file)])
        reading.read_new_documents("1-2026")

        def collect(*_args):
            file.write_bytes(b"%PDF-new")
            return dict(status="buyer_docs_only", files=[str(file)], notice_pdf=None)

        with (
            patch.object(daily_update, "collect", collect),
            patch.object(batch, "notice_context", return_value={}),
        ):
            changes = daily_update.recheck(daily_update.previous_buyers())
        reading.read_new_documents("1-2026")
        self.assertEqual(changes, ["1-2026 — buyer-1.pdf"])
        with database() as db:
            self.assertEqual(db.execute("SELECT text FROM document_pages").fetchall(), [("new",)])

    def test_buyers_are_rechecked_at_least_every_three_days(self):
        today = date.fromisoformat(rome_now()[:10])
        later = [f"{number}-2026" for number in range(10, 40)]
        rows = [(tid, "{}", "[]", None) for tid in (*later, "soon", "moved")]
        for tid, days in [(tid, 30) for tid in (*later, "moved")] + [("soon", 7)]:
            self.add_tender(tid, datetime.now(timezone.utc))
            self.add_details(tid, ((today + timedelta(days=days)).isoformat(), "2026-12-01"))

        def visits(day, moved=()):
            with patch.object(daily_update, "rome_now", return_value=f"{day} 08:00"):
                found = [row[0] for row in daily_update.due(rows, moved)]
                for tid in found:
                    result = dict(files=["a.pdf"], status="buyer_docs_only", changed=[])
                    daily_update._save_visit(tid, result, [])
            return set(found)

        self.assertEqual(visits(today), {*later, "soon", "moved"})
        # The same day again: only a new deadline.
        self.assertEqual(visits(today, ["moved — new date"]), {"moved"})
        following = [visits(today + timedelta(days=days)) for days in (1, 2, 3)]
        self.assertEqual(set.union(*following), {*later, "soon", "moved"})
        for found in following:
            self.assertIn("soon", found)
            self.assertLess(len(found), 25)
        # Nothing waits longer when updates were missed.
        self.assertTrue(visits(today + timedelta(days=6)) >= set(later))

    def test_a_visit_without_files_is_repeated(self):
        rows = [("1-2026", "{}", "[]", None)]
        result = dict(files=[], status="download_error", changed=[])
        daily_update._save_visit("1-2026", result, [])
        self.assertEqual(daily_update.due(rows), rows)
        daily_update._save_visit("1-2026", result | {"files": ["a.pdf"]}, [])
        self.assertEqual(daily_update.due(rows), [])

    def test_progress_is_shown_only_while_an_update_runs(self):
        seen = []

        def look(*_args, **_options):
            seen.append(self.client.get("/updates").json()["progress"])

        def batch(*_args, progress, **_options):
            progress(3, 10)
            look()
            return []

        with (
            runs.only_one(),
            patch.object(daily_update, "add_notices", look),
            patch.object(daily_update.anac, "update", return_value={"new": [], "moved": []}),
            patch.object(daily_update, "refresh_notices", return_value=[]),
            patch.object(daily_update, "run_batch", batch),
            patch.object(daily_update, "coverage", look),
        ):
            self.assertIsNone(self.client.get("/updates").json()["progress"])
            daily_update.refresh()
        self.assertEqual((seen[0]["name"], seen[0]["total"]), ("Looking for new tenders on TED", None))
        self.assertEqual(
            (seen[1]["name"], seen[1]["done"], seen[1]["total"]), ("Collecting documents", 3, 10)
        )
        # The last step proves that the number of steps is right.
        self.assertEqual(seen[-1]["number"], seen[-1]["steps"])
        self.assertIsNone(runs.progress())
        self.assertIsNone(self.client.get("/updates").json()["stopped"])
        runs.show("Cut off here", 1, 8)
        answer = self.client.get("/updates").json()
        self.assertEqual((answer["progress"], answer["stopped"]["name"]), (None, "Cut off here"))

    def test_an_update_can_be_stopped(self):
        stop = lambda: self.client.post("/updates/stop", json={}).json()  # noqa: E731
        self.assertEqual(stop(), {"stopped": False})
        # A real process that holds the lock, like an update started from the page.
        code = (
            "import sys, time; from pathlib import Path; from tender_ai.services import runs; "
            "runs.LOCK = Path(sys.argv[1])\n"
            "with runs.only_one():\n runs.show('Collecting documents', 5, 13, 2, 9); print('ready', flush=True); time.sleep(60)"
        )
        root = Path(__file__).parents[2]
        command = [sys.executable, "-c", code, str(runs.LOCK)]
        with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE) as process:
            self.addCleanup(process.kill)
            self.assertEqual(process.stdout.readline(), b"ready\n")
            self.assertEqual(self.client.get("/updates").json()["progress"]["done"], 2)
            self.assertEqual(stop(), {"stopped": True})
        self.assertLess(process.returncode, 0)
        answer = self.client.get("/updates").json()
        self.assertEqual((answer["running"], answer["stopped"]["done"]), (False, 2))
        # The log tells that a person did it.
        log = runs.LOG.read_text()
        self.assertIn("stopped from the app during step 5: Collecting documents", log)
        self.assertIsNone(runs.cut_off())

    def test_the_log_tells_when_an_update_ended_by_itself(self):
        with (
            patch.object(daily_update, "refresh") as refresh,
            patch.object(daily_update, "wait_for_network"),
            patch.object(daily_update.os, "chdir"),
            patch.object(sys, "argv", ["refresh"]),
            patch("builtins.print") as output,
        ):
            runs.show("Collecting documents", 6, 13)
            runs.note_reading({"7-2026"})
            daily_update.main()
            self.assertIn("ended by itself during step 6: Collecting documents", output.call_args.args[0])
            refresh.assert_called_once_with(["7-2026"])  # Its documents may have caused it.
            output.reset_mock()
            daily_update.main()  # The one before finished.
            output.assert_not_called()
            refresh.assert_called_with([])

    def test_documents_are_read_while_buyers_are_visited(self):
        def visit(*_args, on_files, pending_only=False, **_options):
            if pending_only:
                on_files("2-2026")
                self.assertTrue(both.wait(10))  # Collecting goes on while the documents are read.
            order.append("visited")
            return []

        def read(tid, _stop):
            order.append(tid)
            if {"1-2026", "2-2026"} <= set(order):
                both.set()
            return []

        order, both = [], threading.Event()
        with (
            patch.object(daily_update, "add_notices", return_value=[]),
            patch.object(
                daily_update.anac, "update", return_value={"new": [], "moved": [], "complete": False}
            ),
            patch.object(daily_update, "refresh_notices", return_value=[]),
            patch.object(daily_update, "waiting_documents", return_value=["1-2026", "3-2026"]),
            patch.object(reading, "read_new_documents", side_effect=read),
            patch.object(daily_update, "prepare_rules_of") as rules,
            patch.object(daily_update, "run_batch", side_effect=visit),
            patch.object(daily_update, "coverage"),
        ):
            daily_update.refresh(["3-2026"])
        self.assertEqual(set(order[:2]), {"1-2026", "2-2026"})
        self.assertEqual(order[2:], ["visited", "visited", "3-2026"])
        self.assertEqual({call.args[0] for call in rules.call_args_list}, {"1-2026", "2-2026", "3-2026"})
        problems = self.client.get("/updates").json()["last_run"]["problems"]
        self.assertEqual(len(problems), 1)
        self.assertIn("ANAC stopped answering", problems[0])

    def test_tenders_that_fit_a_company_go_first(self):
        profile = json.loads((Path(__file__).parents[2] / "examples" / "company.json").read_text())
        with database(initialize=True) as db:
            number = alerts.save_company(db, profile)
        found = {"1-2026": "review", "2-2026": "reject", "3-2026": "shortlist", "4-2026": "expired"}
        with patch.object(
            daily_update, "fits", return_value={tid: {"decision": word} for tid, word in found.items()}
        ) as fits:
            self.assertEqual(daily_update.wanted(), {"1-2026", "3-2026"})
        self.assertEqual(fits.call_args.args[1], number)

    def test_reading_stops_when_the_time_is_over(self):
        opened, go_on, stopped = threading.Event(), threading.Event(), []
        self.addCleanup(go_on.set)

        def read(tid, stop):
            if tid == "slow":
                opened.set()
                go_on.wait(10)
                stopped.append(stop.is_set())
            return [f"{tid} problem"]

        with (
            patch.object(reading, "read_new_documents", side_effect=read) as reads,
            patch.object(reading, "readers", return_value=1),
        ):
            reader = reading.UpdateReader(lambda _tid: None)
            for tid in ("quick", "slow", "later"):
                reader.add(tid)
            opened.wait(10)
            # Nobody waits for the slow one, but it is finished.
            self.assertEqual(reader.finish(limit=0.1), ["quick: quick problem"])
            self.assertEqual(stopped, [])
            go_on.set()
            reader.close()
            self.assertEqual(stopped, [True])
        self.assertEqual([call.args[0] for call in reads.call_args_list], ["quick", "slow"])

    def test_the_next_document_waits_when_the_time_is_over(self):
        files = [self.summary.parent / f"buyer-{number}.pdf" for number in (1, 2)]
        for file in files:
            file.write_bytes(b"text")
        with database() as db:
            db.execute("UPDATE tenders SET local_paths = ?", (json.dumps(list(map(str, files))),))
        stop = threading.Event()

        def one(path):
            stop.set()
            return fake_extract(path)

        with patch.object(reading, "extract_pages", side_effect=one):
            reading.read_new_documents("1-2026", stop)
        with database() as db:
            self.assertEqual(reading.unread(db, "1-2026"), [str(files[1])])

    def test_a_file_that_changes_while_it_is_read_is_read_again(self):
        file = self.summary.parent / "buyer-1.pdf"
        file.write_bytes(b"old")
        with database() as db:
            db.execute("UPDATE tenders SET local_paths = ?", (json.dumps([str(file)]),))

        def replaced(path):
            pages = fake_extract(path)
            os.utime(path, (1, 1))
            return pages

        with patch.object(reading, "extract_pages", side_effect=replaced):
            reading.read_new_documents("1-2026")
        with database() as db:
            self.assertEqual(reading.unread(db, "1-2026"), [str(file)])
            reading.read_new_documents("1-2026")
            self.assertEqual(reading.unread(db, "1-2026"), [])

    def test_updates_never_overlap(self):
        with runs.only_one() as first, runs.only_one() as second:
            self.assertEqual((first, second), (True, False))
            self.assertTrue(self.client.get("/updates").json()["running"])
            with patch.object(subprocess, "Popen") as process:
                started = self.client.post("/updates/run", json={}).json()
            self.assertEqual(started, {"started": False})
            process.assert_not_called()
        self.assertFalse(runs.running())
        with (
            patch.object(subprocess, "Popen") as process,
            patch.object(runs, "running", side_effect=[False, True]),
        ):
            self.assertEqual(self.client.post("/updates/run", json={}).json(), {"started": True})
        self.assertEqual(process.call_args.args[0][-1], "refresh")

    def test_schedule_files(self):
        root = Path("/home/a b/100% $x")
        with (
            patch.object(schedule, "BACKEND_DIR", root),
            patch.dict("os.environ", {"TENDER_DATA_DIR": "my data"}),
        ):
            service, timer = schedule.units("07:30")
        self.assertIn("WorkingDirectory=/home/a b/100%% $x\n", service)
        self.assertIn('"/home/a b/100%% $$x/tender.py" refresh', service)
        self.assertIn('Environment="TENDER_DATA_DIR=my data"', service)
        self.assertIn("OnCalendar=*-*-* 07:30:00\nPersistent=true", timer)


if __name__ == "__main__":
    unittest.main()
