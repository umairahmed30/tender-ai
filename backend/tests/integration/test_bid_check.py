"""Test the list of what a bid still needs, and of what does not fit together."""

import re
import unittest
from datetime import date, timedelta

from tender_ai.services.readiness import TEXTS, WARNING
from tests.integration import test_checks

day, profile = test_checks.test_companies.day, test_checks.test_companies.profile
TEXT = """6.1 REQUISITI DI IDONEITÀ PROFESSIONALE Possesso, a pena di esclusione, della certificazione UNI EN ISO 9001.
FILLER
1) Il concorrente deve allegare la domanda di partecipazione, a pena di esclusione.
L'offerta è corredata, a pena di esclusione, da una garanzia provvisoria pari al 2% del valore.
Offerta tecnica 70
Offerta economica 30
""".replace("FILLER", "Il servizio si svolge nelle sedi del Comune. " * 12)


class BidCheckTests(unittest.TestCase):
    tender, write, check = (
        test_checks.CheckTests.tender,
        test_checks.CheckTests.write,
        test_checks.CheckTests.check,
    )

    def setUp(self):
        test_checks.test_companies.CompanyTests.setUp(self)
        self.write(f"6. REQUISITI\n{test_checks.TURNOVER}\n{TEXT}")

    def look(self, **query):
        found = self.client.get("/tenders/1-2026/bid-check", params=query)
        self.assertEqual(found.status_code, 200)
        found = found.json()
        self.assertEqual(found["warning"], WARNING)
        for item in found["items"]:
            # Nothing is listed without the page or the notice that says it.
            self.assertTrue(item["source"] or item["notice_url"], item)
            if item["source"]:
                self.assertTrue(item["source"]["excerpt"] and item["source"]["page"])
        return found

    def item(self, title, **query):
        return next(item for item in self.look(**query)["items"] if item["title"] == title)

    def problems(self, **query):
        return [problem["detail"] for problem in self.look(**query)["problems"]]

    def company(self, **change):
        number = self.client.post("/companies", json={"profile": {**profile(), **change}}).json()["id"]
        return {"company": number}

    def test_what_is_asked_is_missing_until_somebody_ticks_it_off(self):
        self.assertEqual(self.client.get("/tenders/9-2026/bid-check").status_code, 404)
        self.assertEqual(self.item("Application form")["status"], "missing")
        self.assertEqual(self.item("Deadline for offers")["status"], "satisfied")
        guarantee = self.item("Bid guarantee")
        self.assertEqual((guarantee["status"], guarantee["asks"]), ("missing", "2%"))
        self.assertEqual(self.item("Points")["status"], "review")

        self.client.put("/bids/1-2026", json={"status": "preparing"})
        key = guarantee["task"]["key"]
        body = {"tasks": [{"key": key, "title": "Get the guarantee"}]}
        self.client.post("/bids/1-2026/tasks", json=body)
        task = self.item("Bid guarantee")["task"]
        self.assertEqual((task["key"], task["done"]), ("step:guarantee", False))
        self.client.put(f"/bids/1-2026/tasks/{task['id']}", json={"done": True}, headers={"X-Person": "Sara"})
        done = self.item("Bid guarantee")
        self.assertEqual(done["status"], "satisfied")
        self.assertIn("by Sara", done["detail"])

    def test_requirements_follow_the_company_data(self):
        self.assertEqual(self.item("ISO 9001")["status"], "review")
        self.assertEqual(self.item("ISO 9001", **self.company())["status"], "missing")
        held = {
            "certifications": ["ISO 9001"],
            "certificate_expiry": {"ISO 9001": day(300)[:10]},
            "certificate_details": {"ISO 9001": {"scope": "Pulizia"}},
        }
        company = self.company(**held)
        found = self.item("ISO 9001", **company)
        self.assertEqual((found["status"], found["records"][0]["name"]), ("satisfied", "ISO 9001"))
        self.assertIn("no file is named", " ".join(self.problems(**company)))
        late = self.company(**{**held, "certificate_expiry": {"ISO 9001": day(-1)[:10]}})
        self.assertEqual(self.item("ISO 9001", **late)["status"], "missing")
        self.assertIn("ISO 9001 ended on", " ".join(self.problems(**late)))
        self.assertEqual(self.client.get("/tenders/1-2026/bid-check?company=99").status_code, 422)

    def test_problems_name_conflicts_and_what_nobody_checked(self):
        total = self.client.get("/tenders/1-2026").json()["progress"]["total"]
        self.assertIn(f"{total} values were found automatically", " ".join(self.problems()))
        soon = (date.today() + timedelta(days=3)).strftime("%d/%m/%Y")
        self.write(f"Le offerte devono pervenire entro le ore 13:00 del giorno {soon}.\n{TEXT}")
        found = self.look()
        self.assertIn("official notice do not agree", " ".join(p["detail"] for p in found["problems"]))
        self.assertEqual(self.item("Deadline for offers")["status"], "review")

        points = self.item("Points")
        self.check(points["key"], result="wrong", note="Another tender")
        self.assertNotIn("Points", [item["title"] for item in self.look()["items"]])
        self.assertIn("Points was marked as wrong", " ".join(self.problems()))

    def test_a_task_after_the_deadline_and_missing_files(self):
        self.client.put("/bids/1-2026", json={"status": "preparing"})
        self.client.post("/bids/1-2026/tasks", json={"tasks": [{"title": "Sign", "due": day(300)[:10]}]})
        self.assertIn("“Sign” is planned for", " ".join(self.problems()))
        self.tender("2-2026", "Pulizia uffici", day(9))
        found = self.client.get("/tenders/2-2026/bid-check").json()
        self.assertIn("No buyer documents", found["problems"][0]["detail"])

    def test_it_never_says_that_a_bid_is_ready(self):
        for text in TEXTS.values():
            self.assertIsNone(re.search(r"\b(?:ready|compliant|eligible|complete)\b", text, re.I), text)
        self.assertIn("A person must read", WARNING)


if __name__ == "__main__":
    unittest.main()
