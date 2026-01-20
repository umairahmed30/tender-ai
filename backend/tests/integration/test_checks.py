"""Test checking rules, the comparison with the notice, and the history of a tender."""

import json
import sqlite3
import unittest
from datetime import date
from urllib.parse import quote

from tender_ai.database.connection import database
from tender_ai.database.pages import create_pages, replace_pages
from tests.integration import test_companies

TURNOVER = (
    "Fatturato globale maturato nei migliori tre degli ultimi cinque anni non inferiore a € 1.800.000,00."
)
YEAR = date.today().year + 1
DEADLINE = f"Le offerte devono pervenire entro e non oltre le ore 13:00 del giorno 26 gennaio {YEAR}."


class CheckTests(unittest.TestCase):
    tender = test_companies.CompanyTests.tender

    def setUp(self):
        test_companies.CompanyTests.setUp(self)
        self.write(f"{TURNOVER}\n{DEADLINE}")

    def write(self, text):
        path = "docs/1-2026/buyer-aa11.pdf"
        with database(initialize=True) as db:
            create_pages(db)
            db.execute("UPDATE tenders SET local_paths=? WHERE tender_id='1-2026'", (json.dumps([path]),))
            replace_pages(
                db, "1-2026", [("1-2026", path, 1, "DISCIPLINARE DI GARA"), ("1-2026", path, 2, text)]
            )

    def detail(self):
        return self.client.get("/tenders/1-2026").json()

    def rule(self):
        return next(rule for rule in self.detail()["eligibility"] if rule["kind"] == "turnover")

    def check(self, key, person="", **body):
        headers = {"X-Person": quote(person)} if person else {}
        return self.client.put(f"/tenders/1-2026/checks/{key}", json=body, headers=headers)

    def test_a_rule_is_verified_and_taken_back(self):
        rule, before = self.rule(), self.detail()["progress"]
        self.assertEqual((rule["source"], rule["document"]), ("Disciplinare di gara", "buyer-aa11.pdf"))
        self.assertEqual(self.check(rule["key"], "Zoë Khan", result="verified").status_code, 204)
        found = self.rule()["check"]
        self.assertEqual((found["result"], found["person"], found["page"]), ("verified", "Zoë Khan", 2))
        self.assertEqual(self.detail()["progress"], {**before, "checked": 1})
        # The same decision twice is one entry in the history.
        self.check(rule["key"], "Zoë Khan", result="verified")
        address = f"/tenders/1-2026/checks/{rule['key']}"
        self.assertEqual(self.client.delete(address).status_code, 204)
        self.assertEqual(self.client.delete(address).status_code, 404)
        self.assertIsNone(self.rule()["check"])
        self.assertEqual([e["action"] for e in self.detail()["activity"]], ["Took a check back", "Verified"])

    def test_a_wrong_rule_needs_an_explanation(self):
        key = self.rule()["key"]
        self.assertEqual(self.check(key, result="wrong", note=" ").status_code, 422)
        self.assertEqual(self.check(key, result="maybe").status_code, 422)
        self.assertEqual(self.check("0" * 20, result="verified").status_code, 404)
        self.assertEqual(self.check(key, result="wrong", note="It is per lot").status_code, 204)
        self.assertEqual(self.rule()["check"]["note"], "It is per lot")
        self.assertEqual(self.detail()["progress"]["wrong"], 1)

    def test_new_words_need_a_new_check(self):
        self.check(self.rule()["key"], result="verified")
        self.write(f"Premessa. {TURNOVER} {DEADLINE}")
        self.assertEqual(self.rule()["check"]["result"], "verified")
        self.write(f"{TURNOVER.replace('1.800', '2.900')} {DEADLINE}")
        self.assertIsNone(self.rule()["check"])
        self.assertEqual([check["title"] for check in self.detail()["outdated"]], [self.rule()["title"]])

    def test_a_deadline_that_differs_from_the_notice(self):
        fact = self.detail()["facts"][0]
        self.assertEqual(
            (fact["kind"], fact["state"], fact["detail"]), ("deadline", "different", f"{YEAR}-01-26 13:00")
        )
        self.assertEqual(self.detail()["progress"]["conflicts"], 1)
        self.client.put("/bids/1-2026", json={"status": "preparing"})
        self.assertEqual(self.client.get("/bids").json()[0]["progress"]["conflicts"], 1)
        # Reading it correctly does not solve the contradiction.
        self.check(fact["key"], result="verified")
        self.assertEqual(self.detail()["progress"]["conflicts"], 1)
        self.assertEqual(self.check(fact["key"], result="settled").status_code, 422)
        self.check(fact["key"], result="settled", note="The notice is right")
        self.assertEqual(self.detail()["progress"]["conflicts"], 0)
        self.assertEqual(self.check(self.rule()["key"], result="settled", note="x").status_code, 422)

    def test_history_of_a_bid(self):
        headers = {"X-Person": "Ali"}
        self.client.put("/bids/1-2026", json={"status": "interested"}, headers=headers)
        self.client.put("/bids/1-2026", json={"status": "interested"}, headers=headers)
        self.client.put("/bids/1-2026", json={"status": "submitted"}, headers=headers)
        self.client.put("/bids/1-2026", json={"notes": "Call"}, headers=headers)
        self.client.delete("/bids/1-2026")
        entries = [(entry["person"], entry["action"], entry["detail"]) for entry in self.detail()["activity"]]
        self.assertEqual(
            entries,
            [
                ("", "Stopped following", ""),
                ("Ali", "Changed the notes", ""),
                ("Ali", "Changed the status", "Submitted"),
                ("Ali", "Started following", ""),
            ],
        )

    def test_the_history_cannot_be_changed(self):
        self.client.put("/bids/1-2026", json={"status": "interested"})
        for change in ("UPDATE activity SET person='x'", "DELETE FROM activity"):
            with self.assertRaises(sqlite3.IntegrityError), database() as db:
                db.execute(change)
        self.assertEqual(len(self.detail()["activity"]), 1)


if __name__ == "__main__":
    unittest.main()
