"""Test following tenders with a status, notes and warnings about changes."""

import unittest
from datetime import date
from unittest.mock import patch

from tender_ai.database.connection import database
from tender_ai.database.notices import rome_now
from tender_ai.services import daily_update
from tests.integration import test_companies

day, profile = test_companies.day, test_companies.profile


class BidTests(unittest.TestCase):
    setUp = test_companies.CompanyTests.setUp
    tender = test_companies.CompanyTests.tender

    def save(self, tender_id="1-2026", **change):
        return self.client.put(f"/bids/{tender_id}", json=change)

    def bid(self, tender_id="1-2026"):
        return self.client.get(f"/tenders/{tender_id}").json()["bid"]

    def update(self, *documents):
        daily_update.check_companies(set(documents))

    def test_status_and_notes_are_kept(self):
        self.assertIsNone(self.bid())
        self.assertEqual(self.client.get("/bids").json(), [])
        self.assertEqual(self.save().status_code, 204)
        self.assertEqual((self.bid()["status"], self.bid()["notes"]), ("interested", ""))
        self.save(notes="Call the buyer")
        self.save(status="preparing")
        self.assertEqual((self.bid()["status"], self.bid()["notes"]), ("preparing", "Call the buyer"))
        self.save(notes="")
        self.assertEqual(self.bid()["notes"], "")
        self.assertEqual(self.client.delete("/bids/1-2026").status_code, 204)
        self.assertEqual(self.client.delete("/bids/1-2026").status_code, 404)
        self.assertIsNone(self.bid())

    def test_bids_are_listed_by_deadline_and_marked_everywhere(self):
        self.tender("2-2026", "Pulizia scuole", day(5))
        self.tender("3-2026", "Pulizia strade", day(9))
        self.save()
        self.save("2-2026", status="submitted")
        listed = self.client.get("/bids").json()
        self.assertEqual([item["tender_id"] for item in listed], ["2-2026", "1-2026"])
        self.assertEqual(listed[0]["bid"]["status"], "submitted")
        found = {
            item["tender_id"]: item["bid_status"] for item in self.client.get("/tenders").json()["items"]
        }
        self.assertEqual(found, {"1-2026": "interested", "2-2026": "submitted", "3-2026": None})
        matches = self.client.post("/match", json={"profile": profile()}).json()["results"]
        self.assertEqual({m["tender_id"]: m["bid_status"] for m in matches}, found)

    def test_changes_stay_until_confirmed(self):
        self.save()
        self.save(status="preparing")
        self.tender("1-2026", "Servizio di pulizia", day(30))
        self.update("1-2026", "9-2026")
        bid = self.bid()
        self.assertEqual((bid["moved_from"], bid["new_documents"]), (day(20), True))
        # Writing a note does not hide a change.
        self.save(notes="x")
        self.assertEqual(self.client.get("/unread").json(), {"companies": 0, "bids": 1})
        self.assertEqual(self.client.post("/bids/1-2026/seen", json={}).status_code, 204)
        bid = self.bid()
        self.assertEqual((bid["moved_from"], bid["new_documents"]), (None, False))
        self.assertEqual(self.client.get("/unread").json()["bids"], 0)

    def test_finished_bids_are_quiet(self):
        self.save(status="lost")
        self.tender("1-2026", "Servizio di pulizia", day(30))
        self.update("1-2026")
        self.assertEqual(self.client.get("/unread").json()["bids"], 0)
        self.assertEqual((self.bid()["moved_from"], self.bid()["new_documents"]), (None, False))

    def test_a_deadline_that_was_unknown_is_not_a_move(self):
        self.save()
        with database() as db:
            db.execute("UPDATE bids SET deadline=NULL")
        self.update()
        self.assertIsNone(self.bid()["moved_from"])
        self.tender("1-2026", "Servizio di pulizia", day(40))
        self.assertEqual(self.bid()["moved_from"], day(20))

    def test_bids_are_checked_in_every_update(self):
        rows = [("1-2026", "{}", "[]", None)]
        today = date.fromisoformat(rome_now()[:10])
        with database(initialize=True) as db:
            daily_update.create_checks(db)
            db.execute("INSERT INTO buyer_checks VALUES ('1-2026', ?)", (today.isoformat(),))
        self.assertEqual(daily_update.due(rows), [])
        self.save()
        self.assertEqual(daily_update.due(rows), rows)
        self.save(status="won")
        self.assertEqual(daily_update.due(rows), [])

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.save("9-2026").status_code, 404)
        self.assertEqual(self.save(status="maybe").status_code, 422)
        self.assertEqual(self.save(notes="x" * 10_001).status_code, 422)
        self.assertEqual(self.client.post("/bids/9-2026/seen", json={}).status_code, 404)
        self.assertEqual(self.client.post("/bids/1-2026/seen").status_code, 415)
        with patch.dict("os.environ", {"TENDER_API_KEY": "secret"}, clear=False):
            for path in ("/bids", "/unread"):
                self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get("/bids").json(), [])


if __name__ == "__main__":
    unittest.main()
