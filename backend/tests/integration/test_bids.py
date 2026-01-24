"""Test following tenders with a status, notes and warnings about changes."""

import unittest
from datetime import date
from unittest.mock import patch

from tender_ai.database.connection import database
from tender_ai.database.notices import rome_now
from tender_ai.services import daily_update, tasks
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
        self.assertEqual(
            self.client.get("/unread").json(),
            {"companies": 0, "bids": 1, "reminders": 0, "late_tasks": 0, "running": False},
        )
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

    def test_tasks_have_a_status_notes_and_alerts(self):
        self.save()
        url = "/bids/1-2026/tasks"
        dates = {"Late": -1, "Soon": 2, "Later": 9, "Too late": 60}
        items = [{"title": title, "due": day(days)[:10]} for title, days in dates.items()]
        self.client.post(url, json={"tasks": [*items, {"title": "Some day"}]})
        found = self.client.get("/tasks").json()
        self.assertEqual(
            [(task["title"], task["alert"]) for task in found],
            [
                ("Late", "late"),
                ("Soon", "soon"),
                ("Later", None),
                ("Too late", "after_deadline"),
                ("Some day", None),
            ],
        )
        self.assertEqual((found[0]["status"], found[0]["tender_id"]), ("todo", "1-2026"))
        self.assertEqual(self.client.get("/unread").json()["late_tasks"], 1)

        def change(**body):
            return self.client.put(f"{url}/{found[0]['id']}", json=body).status_code

        def task():
            tasks = self.client.get("/tenders/1-2026").json()["tasks"]
            return next(item for item in tasks if item["id"] == found[0]["id"])

        self.assertEqual(change(status="waiting", notes=" Bank will call "), 204)
        self.assertEqual((task()["status"], task()["notes"]), ("waiting", "Bank will call"))
        self.assertEqual((change(status="lost"), change(notes="x" * 2001)), (422, 422))
        # The tick box and the status say the same.
        self.assertEqual(change(status="done"), 204)
        self.assertTrue(task()["done_at"])
        self.assertEqual(self.client.get("/unread").json()["late_tasks"], 0)
        self.assertEqual(change(done=False), 204)
        self.assertEqual((task()["status"], task()["done_at"]), ("todo", None))
        self.save(status="lost")
        self.assertEqual(self.client.get("/tasks").json(), [])

    def test_a_checklist_from_before_gets_the_new_columns(self):
        with database(initialize=True) as db:
            db.execute("DROP TABLE IF EXISTS bid_tasks")
            db.execute("""CREATE TABLE bid_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, tender_id TEXT NOT NULL, key TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', person TEXT NOT NULL DEFAULT '',
                due TEXT, done_at TEXT, done_by TEXT NOT NULL DEFAULT '')""")
            db.execute("INSERT INTO bid_tasks (tender_id, title) VALUES ('1-2026', 'Old')")
            db.execute(
                "INSERT INTO bid_tasks (tender_id, title, done_at) VALUES ('1-2026', 'Done', '2026-01-01')"
            )
        self.save()
        tasks = self.client.get("/tenders/1-2026").json()["tasks"]
        self.assertEqual(
            [(t["title"], t["status"], t["notes"]) for t in tasks],
            [("Old", "todo", ""), ("Done", "done", "")],
        )

    def test_the_checklist_of_a_bid(self):
        def add(*items):
            return self.client.post("/bids/1-2026/tasks", json={"tasks": list(items)})

        self.assertEqual(add({"title": "x"}).status_code, 404)  # Follow it first.
        self.save()
        tender = self.client.get("/tenders/1-2026").json()
        self.assertEqual(tender["tasks"], [])
        steps = tender["suggested_tasks"]
        self.assertIn("step:dgue", [item["key"] for item in steps])
        self.assertEqual(add(*steps[:2]).status_code, 204)
        late = day(-1)[:10]
        self.assertEqual(add({"title": " Call  Marco ", "person": "Sara", "due": late}).status_code, 204)
        tender = self.client.get("/tenders/1-2026").json()
        self.assertEqual(len(tender["suggested_tasks"]), len(steps) - 2)
        first = tender["tasks"][0]  # The one with a date.
        self.assertEqual((first["title"], first["person"], first["due"]), ("Call Marco", "Sara", late))
        self.assertEqual(self.client.get("/today").json()["tasks"], 1)
        self.assertEqual(
            self.client.get("/bids").json()[0]["tasks"], {"total": 3, "done": 0, "next_due": late}
        )

        url = f"/bids/1-2026/tasks/{first['id']}"
        self.assertEqual(
            self.client.put(url, json={"done": True}, headers={"X-Person": "Ali"}).status_code, 204
        )
        done = self.client.get("/tenders/1-2026").json()["tasks"][0]  # It keeps its place.
        self.assertEqual((done["id"], done["done_by"], done["due"]), (first["id"], "Ali", late))
        self.assertEqual(self.client.get("/today").json()["tasks"], 0)
        self.client.put(url, json={"done": False, "due": None, "person": ""})
        task = next(t for t in self.client.get("/tenders/1-2026").json()["tasks"] if t["id"] == first["id"])
        self.assertEqual(
            (task["done_at"], task["done_by"], task["due"], task["person"]), (None, "", None, "")
        )

        self.assertEqual(self.client.put(url, json={"title": "  "}).status_code, 422)
        self.assertEqual(self.client.put(url, json={"due": "2027-02-31"}).status_code, 422)
        self.assertEqual(
            self.client.put(url.replace("1-2026", "9-2026"), json={"done": True}).status_code, 404
        )
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.delete(url).status_code, 404)
        actions = [entry["action"] for entry in self.client.get("/tenders/1-2026").json()["activity"]]
        self.assertEqual(actions[:3], ["Removed a task", "Opened a task again", "Finished a task"])
        self.client.delete("/bids/1-2026")
        self.save()
        self.assertEqual(self.client.get("/tenders/1-2026").json()["tasks"], [])

    def test_requirements_become_tasks(self):
        rules = [
            {"kind": "certificate", "title": "ISO 9001", "detail": "Required", "key": "a"},
            {"kind": "certificate", "title": "ISO 9001", "detail": "Required", "key": "b"},
            {"kind": "turnover", "title": "No financial minimum required", "detail": "", "key": "c"},
            {"kind": "penalty", "title": "Penalty", "detail": "1%", "key": "d"},
        ]
        found = tasks.suggestions(rules, ["2%"], [{"key": "step:dgue"}])
        self.assertEqual([item["key"] for item in found][:3], ["a", "step:guarantee", "step:portal"])
        self.assertEqual(found[0]["title"], "Get the certificate ISO 9001")
        self.assertNotIn("step:dgue", [item["key"] for item in found])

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
