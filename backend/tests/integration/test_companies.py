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

    def ids(self, **query):
        response = self.client.get("/tenders", params=query)
        self.assertEqual(response.status_code, 200, response.text)
        return [item["tender_id"] for item in response.json()["items"]]

    def test_the_list_shows_and_sorts_by_fit(self):
        self.tender("2-2026", "Fornitura di sedie", day(5))
        self.tender("3-2026", "Servizio di pulizia scuole", day(10))
        self.tender("4-2026", "Pulizia di ieri", day(-1))
        company = self.add()
        items = self.client.get("/tenders", params={"company": company, "sort": "fit"}).json()["items"]
        # The best ones first, and among equal ones the closest deadline.
        self.assertEqual([i["tender_id"] for i in items], ["3-2026", "1-2026", "2-2026", "4-2026"])
        self.assertEqual(
            [i["fit"]["decision"] for i in items], ["shortlist", "shortlist", "reject", "expired"]
        )
        self.assertGreater(items[0]["fit"]["score"], items[2]["fit"]["score"])
        self.assertEqual(self.ids(company=company, fitting=True, sort="deadline"), ["3-2026", "1-2026"])
        self.assertIsNone(self.client.get("/tenders").json()["items"][0]["fit"])
        # The page of one tender says the same as the list.
        for item in items:
            url = f"/tenders/{item['tender_id']}"
            one = self.client.get(url, params={"company": company}).json()["fit"]
            self.assertEqual(one, item["fit"])
        self.assertIsNone(self.client.get(url).json()["fit"])
        self.assertEqual(self.client.get(url, params={"company": 99}).status_code, 422)
        self.assertEqual(self.client.get("/tenders?sort=fit").status_code, 422)
        self.assertEqual(self.client.get("/tenders?company=99").status_code, 404)

    def test_the_home_page_counts_what_closes(self):
        for number, (days, cpv) in enumerate(
            [(0, "45"), (3, "33"), (3, "90"), (9, "45"), (40, "45"), (-1, "45")]
        ):
            tender = f"{number + 2}-2026"
            closing = day(days)[:10] + " 23:59"
            self.tender(tender, "Gara", closing)
            with database() as db:
                db.execute("UPDATE tenders SET cpv_codes=? WHERE tender_id=?", (f'["{cpv}000000"]', tender))
        found = self.client.get("/today").json()
        self.assertEqual((found["open"], found["week"], len(found["days"])), (6, 3, 14))
        self.assertEqual(
            found["days"][0], {"day": day(0)[:10], "total": 1, "works": 1, "services": 0, "supplies": 0}
        )
        third = found["days"][3]
        self.assertEqual((third["total"], third["services"], third["supplies"]), (2, 1, 1))
        # A column of the chart opens a list with the same number of tenders.
        self.assertEqual(
            sorted(self.ids(closes_from=third["day"], closes_until=third["day"])), ["3-2026", "4-2026"]
        )

    def test_fit_follows_a_changed_company_and_new_tenders(self):
        company = self.add()
        self.assertEqual(self.ids(company=company, fitting=True), ["1-2026"])
        with patch("tender_ai.services.fit.evaluate_database") as evaluate:
            self.ids(company=company, fitting=True)
            evaluate.assert_not_called()  # Nothing changed, so the kept result is used.
        self.tender("2-2026", "Fornitura di sedie", day(5))
        self.client.put(f"/companies/{company}", json={"profile": profile("Rossi", "sedie")})
        self.assertEqual(self.ids(company=company, fitting=True), ["2-2026"])
        self.tender("3-2026", "Altre sedie", day(6))
        self.assertEqual(sorted(self.ids(company=company, fitting=True)), ["2-2026", "3-2026"])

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
