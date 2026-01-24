"""Integration tests for the HTTP API using a temporary database and fake encoder."""

import json
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from tender_ai.api.app import create_app
from tender_ai.api.routes.tenders import get_encoder
from tender_ai.database.connection import database
from tender_ai.database.pages import replace_pages
from tender_ai.matching.engine import CANONICAL, REGION_ALIASES, normalize_name
from tender_ai.matching.services import normalize_phrase, validate_profile
from tender_ai.ted.notice_details import create_table

FIXTURE_TEXT = "Termine ultimo per la presentazione delle offerte: 11/01/2027 12:00."


class FakeEncoder:
    """Deterministic encoder that produces strong vectors for the fixture page."""

    model_id = "fake-api-v1"

    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(list(texts))
        vectors = []
        for text in texts:
            lowered = text.casefold()
            if "bid submission deadline" in lowered:
                vector = (1.0, 0.0, 0.0)
            elif "11/01/2027" in lowered:
                vector = (0.95, 0.31, 0.0)
            elif "termine ultimo" in lowered:
                vector = (0.8, 0.6, 0.0)
            else:
                vector = (0.0, 0.0, 1.0)
            norm = sum(value * value for value in vector) ** 0.5 or 1.0
            vectors.append([value / norm for value in vector])
        return vectors


def profile():
    return {
        "name": "Test staffing agency",
        "annual_turnover_eur_ex_vat": {str(year): 150000 for year in range(2021, 2026)},
        "services": {"Staffing": ["somministrazione di lavoro", "temporary staff"]},
        "cpv_prefixes": ["796"],
        "regions": ["Calabria"],
    }


class ApiTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.db_path = self.folder / "test.db"
        db_patch = patch("tender_ai.database.connection.DB_PATH", self.db_path)
        db_patch.start()
        self.addCleanup(db_patch.stop)

        self.pdf = self.folder / "disciplinare.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 fixture")
        notice_path = self.folder / "ted.json"
        notice_path.write_text(
            json.dumps(
                {
                    "notices": [
                        {
                            "publication-number": "T-2026",
                            "notice-title": {"ita": "Servizi di somministrazione di lavoro"},
                            "deadline-receipt-tender-date-lot": ["2027-01-11T12:00:00+01:00"],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        with database(initialize=True) as db:
            db.execute(
                """INSERT INTO tenders
                (tender_id, source, publication_date, title, buyer, doc_urls, local_paths,
                 download_status, raw_path, notice_type, cpv_codes, place_of_performance)
                VALUES (?, 'ted', ?, ?, ?, '{}', ?, ?, ?, ?, ?, ?)""",
                (
                    "T-2026",
                    "2026-12-10+01:00",
                    "Servizi di somministrazione di lavoro",
                    "Comune dell&#8217;Aspromonte",
                    json.dumps([str(self.pdf)]),
                    "buyer_docs_only",
                    str(notice_path),
                    "cn-standard",
                    json.dumps(["79620000"]),
                    json.dumps(["ITF61"]),
                ),
            )
            db.execute(
                """INSERT INTO tenders
                (tender_id, source, publication_date, title, buyer, doc_urls, local_paths,
                 download_status, raw_path, notice_type, cpv_codes, place_of_performance)
                VALUES (?, 'ted', ?, ?, ?, '{}', '[]', ?, ?, ?, ?, ?)""",
                (
                    "T2-2026",
                    "2026-12-05+01:00",
                    "Servizi di ristorazione scolastica",
                    "Comune di Milano",
                    "review_required",
                    None,
                    "cn-social",
                    json.dumps(["55500000"]),
                    json.dumps(["ITC4"]),
                ),
            )

        self.encoder = FakeEncoder()
        self.app = create_app()
        self.app.dependency_overrides[get_encoder] = lambda: self.encoder
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def test_root_links_to_the_documentation_and_the_old_page_is_gone(self):
        root = self.client.get("/")
        self.assertEqual(root.status_code, 200)
        self.assertEqual(root.json()["docs"], "/docs")
        self.assertNotIn("ui", root.json())
        self.assertEqual(self.client.get("/ui/").status_code, 404)

        with patch.dict(os.environ, {"TENDER_API_KEY": "secret"}, clear=False):
            for path in ("/tenders", "/catalogue"):
                self.assertEqual(self.client.get(path).status_code, 401)
                allowed = self.client.get(path, headers={"X-API-Key": "secret"})
                self.assertEqual(allowed.status_code, 200)

    def test_health_reports_saved_and_indexed_tenders(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["database"], "ok")
        self.assertEqual(payload["tenders"], 2)
        self.assertEqual(payload["indexed_tenders"], 0)
        self.assertIsInstance(payload["ai_available"], bool)
        self.assertEqual(payload["version"], "0.1.0")

    def test_list_filters_by_region_kind_and_value(self):
        rows = {
            "10-2026": (["ITA", "ITC4C"], ["45233140", "79000000"], "90000"),
            "11-2026": (["ITC45", "ITH35"], ["33100000"], "150000"),
            "12-2026": (["ITA"], ["90910000"], "7000000"),
            "13-2026": ([], [], None),
        }
        with sqlite3.connect(self.db_path) as db:
            create_table(db)
            for tender_id, (places, cpv, value) in rows.items():
                db.execute(
                    "INSERT INTO tenders (tender_id, source, title, place_of_performance, cpv_codes, local_paths) "
                    "VALUES (?, 'ted', 'x', ?, ?, '[]')",
                    (tender_id, json.dumps(places), json.dumps(cpv)),
                )
                notice = {"publication-number": tender_id, "estimated-value-proc": value}
                db.execute(
                    "INSERT INTO notice_details VALUES (?, ?, ?, '[]', '')",
                    (tender_id, tender_id, json.dumps(notice)),
                )
        for query, expected in (
            ("region=ITC4", {"10-2026", "11-2026"}),
            ("region=ITH3", {"11-2026"}),
            ("region=none", {"12-2026", "13-2026"}),
            ("kind=works", {"10-2026"}),
            ("kind=supplies", {"11-2026"}),
            ("kind=services&min_value=1", {"12-2026"}),
            ("max_value=150000", {"10-2026"}),
            ("min_value=150000&max_value=1000000", {"11-2026"}),
            ("region=ITC4&kind=supplies", {"11-2026"}),
        ):
            with self.subTest(query=query):
                items = self.client.get(f"/tenders?{query}").json()["items"]
                self.assertEqual({i["tender_id"] for i in items} & set(rows), expected)
        self.assertEqual(self.client.get("/tenders?region=Lombardia").status_code, 422)

    def test_list_searches_filters_and_paginates(self):
        response = self.client.get("/tenders", params={"limit": 1})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["total"], 2)
        self.assertEqual(payload["limit"], 1)
        self.assertEqual(payload["offset"], 0)
        self.assertEqual(len(payload["items"]), 1)
        item = payload["items"][0]
        self.assertEqual(item["tender_id"], "T-2026")
        self.assertEqual(item["cpv_codes"], ["79620000"])
        self.assertEqual(item["place_of_performance"], ["ITF61"])
        self.assertEqual(item["deadline"], "2027-01-11")
        self.assertEqual(item["document_count"], 1)
        self.assertEqual(item["indexed_pages"], 0)
        self.assertIn("dell’Aspromonte", item["buyer"])

        second = self.client.get("/tenders", params={"limit": 1, "offset": 1}).json()
        self.assertEqual([entry["tender_id"] for entry in second["items"]], ["T2-2026"])

        search = self.client.get("/tenders", params={"q": "ristorazione"}).json()
        self.assertEqual(search["total"], 1)
        self.assertEqual(search["items"][0]["tender_id"], "T2-2026")

        status_filter = self.client.get("/tenders", params={"status": "buyer_docs_only"}).json()
        self.assertEqual([entry["tender_id"] for entry in status_filter["items"]], ["T-2026"])

        escaped = self.client.get("/tenders", params={"q": "%"}).json()
        self.assertEqual(escaped["total"], 0)

    def test_detail_lists_documents_and_unknown_is_404(self):
        response = self.client.get("/tenders/T-2026")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["deadlines"], ["2027-01-11"])
        self.assertEqual(payload["document_count"], 1)
        self.assertEqual(
            payload["documents"],
            [
                {
                    "name": "disciplinare.pdf",
                    "type": "pdf",
                    "pages": 0,
                    "chunks": 0,
                    "label": "disciplinare.pdf",
                    "added_by_hand": False,
                }
            ],
        )
        self.assertEqual(self.client.get("/tenders/missing").status_code, 404)

    def test_match_returns_cited_signals_and_validates_requests(self):
        response = self.client.post(
            "/match",
            json={"profile": profile(), "today": "2026-12-17"},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["profile"], "Test staffing agency")
        self.assertEqual(payload["evaluated"], 2)
        self.assertEqual(payload["shown"], 1)
        self.assertEqual(payload["summary"], {"shortlist": 1, "reject": 1})
        result = payload["results"][0]
        self.assertEqual(result["tender_id"], "T-2026")
        self.assertEqual(result["decision"], "shortlist")
        self.assertGreaterEqual(result["score"], 50)
        signals = {signal["name"]: signal for signal in result["signals"]}
        self.assertEqual(signals["services"]["status"], "pass")
        self.assertEqual(signals["cpv"]["evidence"], ["79620000"])
        self.assertEqual(signals["deadline"]["evidence"], ["2027-01-11"])

        all_results = self.client.post(
            "/match",
            json={"profile": profile(), "today": "2026-12-17", "include_all": True, "limit": 0},
        ).json()
        self.assertEqual(all_results["shown"], 2)
        self.assertEqual(
            {item["tender_id"] for item in all_results["results"]},
            {"T-2026", "T2-2026"},
        )

        single = self.client.post(
            "/match",
            json={"profile": profile(), "today": "2026-12-17", "tender_id": "T2-2026"},
        ).json()
        self.assertEqual(single["evaluated"], 1)
        self.assertEqual(single["summary"], {"reject": 1})

        invalid = self.client.post("/match", json={"profile": {}})
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("profile", invalid.json()["detail"])
        self.assertEqual(
            self.client.post("/match", json={"profile": profile(), "tender_id": "missing"}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/match", json={"profile": profile(), "today": "not-a-date"}).status_code,
            422,
        )

    def test_match_returns_only_the_requested_decisions(self):
        with database() as db:
            replace_pages(db, "T-2026", [("T-2026", str(self.pdf), 1, FIXTURE_TEXT)])
            replace_pages(db, "T2-2026", [("T2-2026", "other.pdf", 1, FIXTURE_TEXT)])

        def match(**options):
            body = {"profile": {**profile(), "regions": ["Lazio"]}, "today": "2026-12-17", **options}
            return self.client.post("/match", json=body)

        def turnover(payload, tender_id):
            result = next(item for item in payload["results"] if item["tender_id"] == tender_id)
            return next(s["detail"] for s in result["signals"] if s["name"] == "turnover")

        some = match(decisions=["outside_region", "shortlist"]).json()
        self.assertEqual([item["decision"] for item in some["results"]], ["outside_region"])
        self.assertEqual((some["evaluated"], some["summary"]["reject"]), (2, 1))
        self.assertIn("No supported turnover clause", turnover(some, "T-2026"))
        self.assertIn("estimated_value", some["results"][0])
        # Documents of rejected tenders are read when those tenders are shown.
        rejected = match(decisions=["reject"]).json()
        self.assertIn("No supported turnover clause", turnover(rejected, "T2-2026"))
        self.assertEqual(match(decisions=[]).json()["results"], [])
        self.assertEqual(match(decisions=["maybe"]).status_code, 422)

    def test_company_form_choices_are_valid_profiles(self):
        choices = self.client.get("/catalogue").json()
        names = [service["name"] for service in choices["services"]]
        self.assertEqual(len(names), len(set(names)))
        for service in choices["services"]:
            with self.subTest(service=service["name"]):
                validate_profile(
                    {
                        "name": "Test",
                        "services": {service["name"]: service["phrases"]},
                        "cpv_prefixes": service["cpv"],
                    }
                )
                for code in service["cpv"]:
                    self.assertRegex(code, r"^\d{2,8}$")
                for phrase in service["phrases"]:
                    self.assertEqual(phrase, normalize_phrase(phrase))
        self.assertEqual(len(choices["regions"]), 20)
        covered = set()
        for region in choices["regions"]:
            name = normalize_name(region)
            self.assertTrue(name in CANONICAL or name in REGION_ALIASES, region)
            covered.update(REGION_ALIASES.get(name, [name]))
        self.assertEqual(covered, set(CANONICAL))

    def test_question_answers_with_citation_reuses_index_and_refuses_off_topic(self):
        indexed = []

        def fake_index(db, tender_id, paths):
            indexed.append((tender_id, list(paths)))
            replace_pages(db, tender_id, [(tender_id, str(paths[0]), 1, FIXTURE_TEXT)])

        with patch("tender_ai.rag.ask.index_pages", side_effect=fake_index) as mock_index:
            response = self.client.post(
                "/tenders/T-2026/questions",
                json={"question": "What is the bid submission deadline?", "top_k": 5},
            )
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["mode"], "extractive")
            self.assertFalse(payload["low_confidence"])
            self.assertIn("11/01/2027", payload["answer"])
            self.assertEqual(payload["citations"][0]["page"], 1)
            self.assertEqual(payload["citations"][0]["label"], "disciplinare.pdf, p. 1")
            self.assertTrue(payload["passages"])
            self.assertEqual(mock_index.call_count, 1)

            self.client.post(
                "/tenders/T-2026/questions",
                json={"question": "What is the bid submission deadline?", "top_k": 5},
            )
            self.assertEqual(mock_index.call_count, 1)

            detail = self.client.get("/tenders/T-2026").json()
            self.assertEqual(detail["indexed_pages"], 1)
            self.assertGreater(detail["indexed_chunks"], 0)
            self.assertEqual(detail["documents"][0]["pages"], 1)

            off_topic = self.client.post(
                "/tenders/T-2026/questions",
                json={"question": "Who won the 2022 World Cup?"},
            )
            self.assertEqual(off_topic.status_code, 200)
            self.assertEqual(off_topic.json()["mode"], "refusal")
            self.assertEqual(off_topic.json()["citations"], [])

            refreshed = self.client.post(
                "/tenders/T-2026/questions",
                json={"question": "What is the bid submission deadline?", "refresh": True},
            )
            self.assertEqual(refreshed.status_code, 200)
            self.assertEqual(mock_index.call_count, 2)

    def test_question_errors_for_missing_documents_and_invalid_input(self):
        no_docs = self.client.post(
            "/tenders/T2-2026/questions",
            json={"question": "When is the deadline?"},
        )
        self.assertEqual(no_docs.status_code, 409)
        self.assertIn("no downloaded PDFs", no_docs.json()["detail"])
        self.assertEqual(
            self.client.post(
                "/tenders/missing/questions",
                json={"question": "When is the deadline?"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/tenders/T-2026/questions", json={"question": "   "}).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/tenders/T-2026/questions", json={"question": "Deadline?", "top_k": 100}
            ).status_code,
            422,
        )

    def test_missing_model_returns_503(self):
        app = create_app()
        with (
            patch("tender_ai.api.routes.tenders.encoder", side_effect=ImportError("model not installed")),
            TestClient(app, raise_server_exceptions=False) as client,
        ):
            response = client.post(
                "/tenders/T-2026/questions",
                json={"question": "When is the deadline?"},
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("unavailable", response.json()["detail"])

    def test_api_key_protects_routes_but_not_health(self):
        with patch.dict(os.environ, {"TENDER_API_KEY": "secret"}, clear=False):
            self.assertEqual(self.client.get("/health").status_code, 200)
            missing = self.client.get("/tenders")
            self.assertEqual(missing.status_code, 401)
            self.assertEqual(missing.headers["www-authenticate"], "ApiKey")
            wrong = self.client.get("/tenders", headers={"X-API-Key": "wrong"})
            self.assertEqual(wrong.status_code, 401)
            non_ascii = self.client.get("/tenders", headers={b"X-API-Key": b"cl\xe9"})
            self.assertEqual(non_ascii.status_code, 401)
            allowed = self.client.get("/tenders", headers={"X-API-Key": "secret"})
            self.assertEqual(allowed.status_code, 200)
            protected_post = self.client.post("/match", json={"profile": profile()})
            self.assertEqual(protected_post.status_code, 401)

    def test_cors_origin_is_optional(self):
        with patch.dict(os.environ, {"TENDER_CORS_ORIGINS": "https://ui.example"}, clear=False):
            app = create_app()
            with TestClient(app) as client:
                response = client.get("/health", headers={"Origin": "https://ui.example"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "https://ui.example")

    def test_database_errors_return_503(self):
        with (
            patch("tender_ai.database.connection.DB_PATH", self.folder),
            TestClient(self.app, raise_server_exceptions=False) as client,
        ):
            response = client.get("/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "Database unavailable."})


if __name__ == "__main__":
    unittest.main()
