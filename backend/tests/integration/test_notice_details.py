"""Official TED data, using the field layout returned by the live search API."""

import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

from tender_ai.api.app import create_app
from tender_ai.collector import by_hand
from tender_ai.database import notice_summary
from tender_ai.database.connection import database
from tender_ai.database.notices import (
    TED_FILE,
    deadlines,
    describe_history,
    details,
    is_open,
    latest_deadlines,
    repeated,
    same_tender,
)
from tender_ai.documents.document_text import extract_pages
from tender_ai.extraction.extract import extract
from tender_ai.services import daily_update
from tender_ai.ted import client, fetch_notices, notice_details


def notice(number, published, day, clock="12:00:00", procedure="p1", **extra):
    return {
        "publication-number": number,
        "publication-date": f"{published}+01:00",
        "notice-type": "cn-standard",
        "procedure-identifier": procedure,
        "buyer-name": {"ita": ["A.O. San Giovanni Addolorata"]},
        "notice-title": {"ita": "Italia – Servizi – SERVIZI DI INGEGNERIA", "eng": "Engineering"},
        "description-proc": {"ita": "Procedura aperta in due lotti"},
        "deadline-receipt-tender-date-lot": [f"{day}+01:00"] * 2,
        "deadline-receipt-tender-time-lot": [f"{clock}+01:00"] * 2,
        "estimated-value-proc": "1931145.46",
        "estimated-value-cur-proc": "EUR",
        "duration-period-value-lot": ["24", "24"],
        "duration-period-unit-lot": ["MONTH", "MONTH"],
        "selection-criterion-description-lot": {"ita": ["Iscrizione al registro di commercio"]},
        "guarantee-required-lot": ["true", "true"],
        "guarantee-required-description-lot": {"ita": ["Garanzia provvisoria pari al 2%"]},
        "classification-cpv": ["71250000", "71250000"],
        "document-url-lot": ["https://buyer.example/PortaleAppalti/it/procedure/codice/G1"],
        "BT-15-Lot": ["https://buyer.example/PortaleAppalti/it/procedure/codice/G1"],
        **extra,
    }


FIRST = notice("100-2026", "2026-11-01", "2026-12-28", "13:00:00")
AWARD = {
    "publication-number": "300-2026",
    "publication-date": "2027-03-01+01:00",
    "procedure-identifier": "p1",
}
MOVED = notice(
    "200-2026",
    "2026-12-24",
    "2027-01-22",
    "13:00:00",
    **{"change-reason-description": {"ita": "Aggiornamento dati a seguito di Proroga"}},
)


class NoticeDetailsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.published = [FIRST]
        for target in (
            patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"),
            patch.object(notice_summary, "DOCS_DIR", self.folder / "docs"),
            patch.object(fetch_notices, "RAW_DIR", self.folder / "raw"),
            patch.object(notice_details.time, "sleep"),
            patch("requests.post", side_effect=self.ted),
        ):
            target.start()
            self.addCleanup(target.stop)
        with database(initialize=True) as db:
            fetch_notices.save_notice(db, FIRST, "raw.json", False)

    def ted(self, url, json=None, timeout=None):
        query = json["query"]
        found = [
            item
            for item in self.published
            if "buyer-country" in query
            or f'"{item["publication-number"]}"' in query
            or f'"{item["procedure-identifier"]}"' in query
        ]
        reply = requests.Response()
        reply.status_code = 200
        reply._content = __import__("json").dumps({"notices": found}).encode()
        return reply

    def test_a_short_ted_problem_does_not_stop_the_check(self):
        broken = requests.Response()
        broken.status_code = 502
        good = self.ted("", {"query": '"100-2026"'})
        with patch("requests.post", side_effect=[broken, requests.ConnectionError(), good]) as post:
            self.assertIs(client.post_search({"query": "x"}), good)
        self.assertEqual(post.call_count, 3)
        with patch("requests.post", return_value=broken) as post, self.assertRaises(requests.HTTPError):
            client.post_search({"query": "x"})
        self.assertEqual(post.call_count, 4)  # Then the update reports it and goes on.

    def test_a_search_that_ted_rejects_is_not_repeated(self):
        rejected = requests.Response()
        rejected.status_code, rejected._content = 400, b"bad query"
        with patch("requests.post", return_value=rejected) as post, self.assertRaises(ValueError):
            client.post_search({"query": "x"})
        self.assertEqual(post.call_count, 1)

    def test_an_update_soon_after_another_asks_only_for_what_is_missing(self):
        seen = []
        with database(initialize=True) as db:
            notice_details.update(db, progress=lambda done, total: seen.append((done, total)))
            self.assertEqual(notice_details.recently_updated(db), {"100-2026"})
        self.assertEqual(seen, [(0, 2), (1, 2)])
        with (
            patch.object(daily_update, "rome_now", return_value="2026-12-20 10:00"),
            patch.object(daily_update, "update", return_value={"moved": []}) as update,
        ):
            daily_update.refresh_notices()
            self.assertEqual(update.call_args.args[1], [])
            with database() as db:
                db.execute("UPDATE notice_details SET updated_at = '2026-01-01T00:00:00+00:00'")
            daily_update.refresh_notices()
            self.assertEqual(update.call_args.args[1], ["100-2026"])
        # A tender that closed long ago is not followed any more.
        with (
            patch.object(daily_update, "rome_now", return_value="2027-03-01 10:00"),
            patch.object(daily_update, "update", return_value={"moved": []}) as update,
        ):
            daily_update.refresh_notices()
            self.assertEqual(update.call_args.args[1], [])

    def test_a_search_that_is_too_long_is_sent_in_halves(self):
        sent = []

        def search(query):
            sent.append(query.count('"') // 2)
            if sent[-1] > 2:
                raise ValueError("too long")
            return [{"q": query}]

        with patch.object(notice_details, "search", side_effect=search):
            found = list(notice_details.search_all("publication-number", ["1", "2", "3", "4", "5"]))
        self.assertEqual(sent, [5, 2, 3, 1, 2])
        self.assertEqual(len(found), 3)

    def update(self):
        with database(initialize=True) as db:
            return notice_details.update(db)

    def paths(self):
        with database(read_only=True) as db:
            return json.loads(db.execute("SELECT local_paths FROM tenders").fetchone()[0])

    def test_summary_is_readable_by_the_extractor(self):
        self.assertEqual(self.update()["written"], 1)
        path = Path(self.paths()[0])
        self.assertEqual(path.name, TED_FILE)
        fields = extract([path], page_reader=extract_pages)["fields"]
        self.assertEqual(fields["deadline"][0]["value"], "2026-12-28 13:00")
        self.assertEqual(fields["contract_value"][0]["value"], "€ 1.931.145,46")
        self.assertEqual(fields["cpv"][0]["value"], "71250000")
        report = extract([path], page_reader=extract_pages)
        self.assertEqual(report["checklist"]["duration"][0]["detail"], "24 mesi")
        self.assertIn("Read the buyer's full documents", path.read_text())

    def test_later_version_moves_the_deadline(self):
        self.update()
        self.published = [FIRST, AWARD, MOVED]
        result = self.update()
        self.assertEqual(result["moved"], ["100-2026"])
        with database(read_only=True) as db:
            self.assertEqual(latest_deadlines(db), {"100-2026": ["2027-01-22"]})
            steps = notice_details.saved_history(db, "100-2026")
        self.assertIn("2026-12-28 13:00 → 2027-01-22 13:00", describe_history(steps))
        text = Path(self.paths()[0]).read_text()
        self.assertIn("22/01/2027 ore 13:00", text)
        self.assertIn("Proroga", text)
        # The history is context. Only the current deadline is extracted.
        report = extract([Path(self.paths()[0])], page_reader=extract_pages)
        self.assertEqual({d["value"] for d in report["fields"]["deadline"]}, {"2027-01-22 13:00"})
        self.assertEqual(report["deadline_changes"]["status"], "none")

    def test_buyer_files_replace_the_summary(self):
        self.update()
        self.assertEqual([row[0] for row in by_hand.missing()], ["100-2026"])
        source = self.folder / "Disciplinare.pdf"
        source.write_bytes(b"%PDF-1.4 test")
        with patch.object(by_hand, "DOCS_DIR", self.folder / "docs"):
            by_hand.import_documents("100-2026", [source])
        self.assertEqual([Path(path).name for path in self.paths()], ["manual-Disciplinare.pdf"])
        self.assertEqual(self.update()["written"], 0)
        self.assertEqual(by_hand.missing(), [])

    def test_add_keeps_one_open_notice_per_procedure(self):
        self.update()
        future = (date.today() + timedelta(days=20)).isoformat()
        past = (date.today() - timedelta(days=1)).isoformat()
        site = {"BT-15-Lot": ["https://buyer.tuttogare.it/gare/dettaglio.php?codice=1"]}
        self.published = [
            notice("501-2026", "2026-12-24", future, procedure="p2", **site),
            notice("401-2026", "2026-12-01", future, procedure="p2"),
            notice("502-2026", "2026-12-24", future, procedure="p3"),
            notice("503-2026", "2026-12-24", past, procedure="p4"),
            MOVED,
        ]
        self.assertEqual(notice_details.add_notices(10), ["501-2026", "502-2026"])
        with database(read_only=True) as db:
            states = dict(db.execute("SELECT tender_id, download_status FROM tenders"))
        self.assertEqual(states["501-2026"], "pending")
        # Every buyer is visited once, also on sites that are not known yet.
        self.assertEqual(states["502-2026"], "pending")

    def test_add_knows_tenders_saved_before_ted_data(self):
        # 100-2026 was saved without TED data, so its procedure is still unknown.
        future = (date.today() + timedelta(days=20)).isoformat()
        self.published = [FIRST, notice("600-2026", "2026-12-24", future)]
        self.assertEqual(notice_details.add_notices(10), [])

    def test_repeated_versions_are_hidden_but_kept(self):
        self.published = [FIRST, MOVED]
        with database() as db:
            fetch_notices.save_notice(db, MOVED, "raw.json", False)
        self.update()
        with database(read_only=True) as db:
            self.assertEqual(repeated(db), {"200-2026"})
            facts = details(db)["100-2026"]
        self.assertEqual(facts["deadline_at"], "2027-01-22 13:00")
        self.assertEqual(facts["estimated_value"], 1931145.46)
        client = TestClient(create_app())
        self.addCleanup(client.close)
        self.assertEqual(client.get("/health").json()["tenders"], 1)
        listed = client.get("/tenders").json()
        self.assertEqual([item["tender_id"] for item in listed["items"]], ["100-2026"])
        self.assertEqual(listed["items"][0]["deadline_changes"], 1)
        self.assertEqual(client.get("/tenders", params={"with_documents": True}).json()["total"], 0)
        page = client.get("/tenders/100-2026").json()
        self.assertEqual(len(page["history"]), 2)
        self.assertEqual(page["durations"], ["24 mesi"])
        # An old link to the repeated notice still opens.
        self.assertEqual(client.get("/tenders/200-2026").status_code, 200)

    def test_procedure_id_shared_by_different_tenders(self):
        # Some buyers send the same procedure ID with every tender.
        def other(number, day, title):
            return notice(number, "2026-12-24", day, **{"notice-title": {"ita": title}})

        future = (date.today() + timedelta(days=30)).isoformat()
        self.published = [FIRST, other("800-2026", future, "Mensa scolastica")]
        self.assertEqual(notice_details.add_notices(10), ["800-2026"])
        self.update()
        with database(read_only=True) as db:
            self.assertEqual(repeated(db), set())
            self.assertEqual(latest_deadlines(db)["100-2026"], ["2026-12-28"])
            self.assertEqual(len(details(db)["100-2026"]["history"]), 1)

    def test_same_tender_follows_official_links(self):
        first = {**FIRST, "notice-identifier": "a" * 36}
        changed = {
            **MOVED,
            "notice-title": {"ita": "Titolo corretto"},
            "change-notice-version-identifier": "a" * 36 + "-01",
        }
        third = {
            **changed,
            "publication-number": "201-2026",
            "change-notice-version-identifier": "200-2026",
            "notice-title": {"ita": "Altro titolo"},
        }
        unrelated = {**AWARD, "notice-title": {"ita": "Pulizie"}}
        for own in (first, third):
            group = same_tender(own, [first, changed, third, unrelated])
            numbers = {item["publication-number"] for item in group}
            self.assertEqual(numbers, {"100-2026", "200-2026", "201-2026"})

    def test_open_uses_italian_time(self):
        with patch("tender_ai.database.notices.rome_now", return_value="2026-12-24 13:00"):
            self.assertTrue(is_open("2026-12-24"))
            self.assertTrue(is_open("2026-12-24 13:00"))
            self.assertFalse(is_open("2026-12-24 12:59"))
            self.assertFalse(is_open("2026-12-23"))

    def test_list_filters_closed_tenders_and_sorts(self):
        def day(offset):
            return (date.today() + timedelta(days=offset)).isoformat()

        self.published = [
            notice("100-2026", "2026-11-01", day(-3)),
            notice("701-2026", "2026-12-01", day(9), procedure="p7"),
            notice("702-2026", "2026-12-02", day(5), procedure="p8", **{"estimated-value-proc": "10"}),
        ]
        with database() as db:
            for item in self.published[1:]:
                fetch_notices.save_notice(db, item, "raw.json", False)
        self.update()
        client = TestClient(create_app())
        self.addCleanup(client.close)

        def ids(**params):
            return [i["tender_id"] for i in client.get("/tenders", params=params).json()["items"]]

        self.assertEqual(ids(sort="deadline"), ["702-2026", "701-2026", "100-2026"])
        self.assertEqual(ids(sort="deadline", open_only=True), ["702-2026", "701-2026"])
        self.assertEqual(ids(sort="value", open_only=True), ["701-2026", "702-2026"])

    def test_times_keep_the_printed_clock(self):
        def at(clock):
            item = {"deadline-receipt-tender-date-lot": ["2027-01-15+01:00"]}
            return deadlines({**item, "deadline-receipt-tender-time-lot": [clock]})

        self.assertEqual(at("12:00:00+02:00"), ["2027-01-15 12:00"])
        self.assertEqual(at("11:00:00Z"), ["2027-01-15 12:00"])
        self.assertEqual(at("not a time"), ["2027-01-15"])

    def test_refresh_rechecks_open_tenders_under_review(self):
        self.published = [notice("100-2026", "2026-11-01", (date.today() + timedelta(days=9)).isoformat())]
        self.update()
        self.assertEqual(daily_update.previous_buyers(), [])
        with database() as db:
            db.execute("UPDATE tenders SET local_paths='[\"a.pdf\"]', download_status='review_required'")
        self.assertEqual([row[0] for row in daily_update.previous_buyers()], ["100-2026"])
        self.published = [notice("100-2026", "2026-11-01", (date.today() - timedelta(days=9)).isoformat())]
        self.update()
        self.assertEqual(daily_update.previous_buyers(), [])
