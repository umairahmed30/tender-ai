"""Test saved companies and the alerts that updates create for them."""

import json
import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from tender_ai.api.app import create_app
from tender_ai.database.connection import database
from tender_ai.database.notices import deadline_moved, rome_now
from tender_ai.services import alerts
from tender_ai.ted.notice_details import create_table


def day(days):
    return (date.fromisoformat(rome_now()[:10]) + timedelta(days=days)).isoformat() + " 12:00"


def profile(name="Rossi", word="pulizia"):
    return {"name": name, "services": {"Your words": [word]}}


class CompanyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = patch("tender_ai.database.connection.DB_PATH", Path(temp.name) / "test.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(create_app())
        self.tender("1-2026", "Servizio di pulizia", day(20))

    def tender(self, tender_id, title, deadline):
        with database(initialize=True) as db:
            create_table(db)
            db.execute(
                "INSERT OR REPLACE INTO tenders (tender_id, source, title, buyer, local_paths) "
                "VALUES (?, 'ted', ?, 'Comune', '[]')",
                (tender_id, title),
            )
            notice = {
                "notice-title": {"ita": title},
                "publication-number": tender_id,
                "deadline-receipt-tender-date-lot": [deadline[:10]],
            }
            steps = [{"deadline": deadline, "notice": tender_id, "published": "2026-12-01", "reason": ""}]
            db.execute(
                "INSERT OR REPLACE INTO notice_details VALUES (?, ?, ?, ?, '')",
                (tender_id, tender_id, json.dumps(notice), json.dumps(steps)),
            )

    def add(self, *args):
        response = self.client.post("/companies", json={"profile": profile(*args)})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def update(self, *documents, at=None):
        with patch.object(alerts, "rome_now", return_value=at or rome_now()), database() as db:
            return alerts.check_companies(db, set(documents))

    def news(self, days=7):
        return {
            company["name"]: {
                item["tender_id"]: [change["kind"] for change in item["changes"]]
                for item in company["alerts"]
            }
            for company in self.client.get(f"/alerts?days={days}").json()
        }

    def test_only_real_changes_are_reported(self):
        self.add()
        # What fitted when the company was saved is not news.
        self.assertEqual(self.news(), {"Rossi": {}})
        self.assertEqual(self.update(), [("Rossi", {"new": 0, "deadline": 0, "documents": 0})])

        self.tender("2-2026", "Servizio di pulizia uffici", day(15))
        self.tender("3-2026", "Fornitura di farmaci", day(15))
        self.tender("1-2026", "Servizio di pulizia", day(30))
        report = self.update("1-2026", "2-2026", "3-2026")
        self.assertEqual(report, [("Rossi", {"new": 1, "deadline": 1, "documents": 1})])
        found = self.client.get("/alerts").json()[0]["alerts"]
        self.assertEqual([item["tender_id"] for item in found], ["2-2026", "1-2026"])
        moved = next(change for change in found[1]["changes"] if change["kind"] == "deadline")
        self.assertEqual((moved["before"], moved["after"]), (day(20), day(30)))
        self.assertEqual((found[0]["buyer"], found[0]["decision"]), ("Comune", "shortlist"))
        self.assertEqual(self.client.get("/companies").json()[0]["unread"], 2)
        # Nothing is reported twice.
        self.assertEqual(self.update(), [("Rossi", {"new": 0, "deadline": 0, "documents": 0})])

    def test_a_time_added_to_the_same_day_is_not_a_move(self):
        self.assertFalse(deadline_moved("2027-01-08", "2027-01-08 16:00"))
        self.assertTrue(deadline_moved("2027-01-08", "2027-01-09 16:00"))
        self.assertTrue(deadline_moved("2027-01-08 12:00", "2027-01-08 16:00"))
        self.assertFalse(deadline_moved(None, "2027-01-08"))

    def test_marking_as_read_keeps_later_news(self):
        number = self.add()
        self.tender("2-2026", "Pulizia scuole", day(15))
        self.update(at=day(-2)[:10] + " 08:00")
        self.tender("3-2026", "Pulizia strade", day(15))
        self.update()
        until = day(-2)[:10] + " 08:00"
        seen = self.client.post(f"/companies/{number}/seen", json={"until": until})
        self.assertEqual(seen.status_code, 204, seen.text)
        self.assertEqual(self.client.get("/companies").json()[0]["unread"], 1)
        # Read ones stay visible for the chosen period.
        self.assertEqual(set(self.news(days=1)["Rossi"]), {"3-2026"})
        self.assertEqual(set(self.news(days=7)["Rossi"]), {"2-2026", "3-2026"})
        bad = self.client.post(f"/companies/{number}/seen", json={"until": "now"})
        self.assertEqual(bad.status_code, 422)

    def test_closed_or_unsuitable_tenders_are_hidden(self):
        number = self.add()
        self.tender("2-2026", "Pulizia scuole", day(15))
        self.tender("3-2026", "Pulizia strade", day(15))
        self.update()
        self.tender("2-2026", "Pulizia scuole", day(-1))
        self.tender("3-2026", "Lavori stradali", day(15))
        self.update()
        self.assertEqual(self.news(), {"Rossi": {}})
        # A closed tender that gets a new deadline is news again, but not a new tender.
        self.tender("2-2026", "Pulizia scuole", day(25))
        self.assertEqual(self.update(), [("Rossi", {"new": 0, "deadline": 1, "documents": 0})])
        self.assertEqual(self.client.get("/companies").json()[0]["id"], number)

    def test_changing_a_company_starts_from_what_fits_now(self):
        number = self.add()
        self.tender("2-2026", "Pulizia scuole", day(15))
        self.tender("4-2026", "Fornitura di farmaci", day(15))
        self.update()
        changed = self.client.put(f"/companies/{number}", json={"profile": profile("Bianchi", "farmaci")})
        self.assertEqual((changed.status_code, changed.json()["name"]), (200, "Bianchi"))
        self.assertEqual(self.news(), {"Bianchi": {}})
        self.assertEqual(self.update(), [("Bianchi", {"new": 0, "deadline": 0, "documents": 0})])

    def test_companies_are_separate_and_can_be_deleted(self):
        first, second = self.add(), self.add("Verdi", "farmaci")
        self.tender("2-2026", "Pulizia scuole", day(15))
        self.update()
        self.assertEqual(self.news(), {"Rossi": {"2-2026": ["new"]}, "Verdi": {}})
        self.assertEqual(self.client.delete(f"/companies/{second}").status_code, 204)
        self.assertEqual(self.client.delete(f"/companies/{second}").status_code, 404)
        # Numbers are not used again, because a browser may remember an old one.
        self.assertGreater(self.add("Neri", "farmaci"), second)
        self.client.delete(f"/companies/{first}")
        self.assertEqual(list(self.news()), ["Neri"])

    def test_a_change_is_saved_before_the_answer_is_sent(self):
        app, seen = self.client.app, []

        async def watch(scope, receive, send):
            async def spy(message):
                if scope["type"] == "http" and message["type"] == "http.response.start":
                    with database() as db:
                        seen.append(db.execute("SELECT COUNT(*) FROM companies").fetchone()[0])
                await send(message)

            await app(scope, receive, spy)

        TestClient(watch).post("/companies", json={"profile": profile()})
        self.assertEqual(seen, [1])

    def test_bad_requests_are_refused(self):
        for bad in ({}, {"profile": {"name": "x"}}, {"profile": profile("x", "y" * 200_000)}):
            self.assertEqual(self.client.post("/companies", json=bad).status_code, 422)
        self.assertEqual(self.client.put("/companies/9", json={"profile": profile()}).status_code, 404)
        plain = self.client.post(
            "/companies", content=json.dumps({"profile": profile()}), headers={"Content-Type": "text/plain"}
        )
        self.assertEqual(plain.status_code, 415)
        with patch.dict(os.environ, {"TENDER_API_KEY": "secret"}, clear=False):
            for path in ("/companies", "/alerts"):
                self.assertEqual(self.client.get(path).status_code, 401)
        with patch.object(alerts, "MAX_COMPANIES", 1):
            self.add()
            full = self.client.post("/companies", json={"profile": profile()})
        self.assertEqual(full.status_code, 422)

    def test_summary(self):
        self.assertEqual(
            alerts.summary({"new": 3, "deadline": 1, "documents": 2}),
            "3 new tenders, 1 deadline moved, 2 got new documents",
        )
        self.assertEqual(alerts.summary({"new": 0, "deadline": 0, "documents": 0}), "nothing new")


if __name__ == "__main__":
    unittest.main()
