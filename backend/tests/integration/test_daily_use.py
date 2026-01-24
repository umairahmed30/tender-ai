"""Test hiding tenders, kept searches, reminders and the marks in the list."""

import json
import unittest
from unittest.mock import patch

from tender_ai.database.connection import database
from tender_ai.database.pages import replace_pages
from tests.integration import test_companies

day, profile = test_companies.day, test_companies.profile
DEADLINE = "Termine ultimo per la presentazione delle offerte: ore 12:00 del giorno {}."
TURNOVER = (
    "Il concorrente deve possedere un fatturato globale minimo annuo riferito agli ultimi tre "
    "esercizi non inferiore a € 1.800.000,00 IVA esclusa."
)


class DailyUseTests(test_companies.CompanyTests):
    def setUp(self):
        super().setUp()
        self.tender("2-2026", "Servizio di pulizia scuole", day(9))

    def total(self, **query):
        return self.client.get("/tenders", params=query).json()["total"]

    def test_a_hidden_tender_leaves_the_lists_until_it_is_shown_again(self):
        company = self.add()
        self.tender("3-2026", "Pulizia nuova", day(12))
        with database() as db:
            test_companies.alerts.check_companies(db)
        self.assertEqual(self.client.get("/unread").json()["companies"], 1)
        self.assertEqual(self.client.put("/tenders/3-2026/hidden").status_code, 204)
        self.assertEqual(self.client.put("/tenders/99-2026/hidden").status_code, 404)

        self.assertEqual((self.total(), self.total(hidden="without"), self.total(hidden="only")), (3, 2, 1))
        self.assertTrue(self.client.get("/tenders/3-2026").json()["hidden"])
        self.assertEqual(self.client.get("/today").json()["open"], 2)
        self.assertEqual(self.client.get("/missing").json()["total"], 2)
        self.assertEqual(self.client.get("/unread").json()["companies"], 0)
        self.assertEqual(self.client.get("/alerts").json()[0]["alerts"], [])
        found = self.client.post("/match", json={"profile": profile()}).json()
        self.assertEqual((found["evaluated"], len(found["results"])), (2, 2))
        self.assertEqual(self.total(company=company, fitting=True, hidden="without"), 2)

        # Following it shows that somebody wants it after all.
        self.client.put("/bids/3-2026", json={"status": "interested"})
        self.assertEqual(self.total(hidden="without"), 3)
        self.client.delete("/bids/3-2026")
        self.client.delete("/tenders/3-2026/hidden")
        self.assertEqual(self.total(hidden="without"), 3)

    def test_searches_are_kept_renamed_and_deleted(self):
        def save(name, query="region=ITC4"):
            return self.client.post("/searches", json={"name": name, "query": query}).status_code

        self.assertEqual((save(" Cleaning  north "), save("b", "kind=works")), (204, 204))
        self.assertEqual(save("Lombardia"), 204)  # The same search again only gets the new name.
        found = self.client.get("/searches").json()
        self.assertEqual([item["name"] for item in found], ["b", "Lombardia"])
        self.assertEqual([save(" "), save("x", ""), save("x" * 81)], [422, 422, 422])
        self.assertEqual(self.client.delete(f"/searches/{found[0]['id']}").status_code, 204)
        self.assertEqual(self.client.delete(f"/searches/{found[0]['id']}").status_code, 404)
        self.assertEqual(len(self.client.get("/searches").json()), 1)

    def test_reminders_come_once_for_each_stage(self):
        for tender in ("1-2026", "2-2026"):
            self.client.put(f"/bids/{tender}", json={"status": "preparing"})
        self.assertEqual(self.client.get("/reminders").json(), [])

        def current():
            return [(item["tender_id"], item["stage"]) for item in self.client.get("/reminders").json()]

        for days, stage in ((7, 7), (4, 7), (3, 3), (1, 1), (0, 1)):
            self.tender("2-2026", "Servizio di pulizia scuole", day(days)[:10] + " 23:59")
            self.assertEqual(current(), [("2-2026", stage)], days)
        self.assertEqual(self.client.get("/unread").json()["reminders"], 1)
        self.assertEqual(self.client.delete("/reminders/2-2026").status_code, 204)
        self.assertEqual(current(), [])
        self.assertEqual(self.client.delete("/reminders/2-2026").status_code, 404)
        # Another deadline starts again, and an offer that was sent needs none.
        self.tender("2-2026", "Servizio di pulizia scuole", day(2))
        self.assertEqual(current(), [("2-2026", 3)])
        self.client.put("/bids/2-2026", json={"status": "submitted"})
        self.assertEqual(current(), [])

    def test_the_list_marks_conflicts_and_checks(self):
        other = day(15)[:10]
        words = DEADLINE.format("/".join(reversed(other.split("-"))))
        with database() as db:
            path = "docs/1-2026/disciplinare.pdf"
            db.execute("UPDATE tenders SET local_paths=? WHERE tender_id='1-2026'", (json.dumps([path]),))
            replace_pages(db, "1-2026", [("1-2026", path, 1, words), ("1-2026", path, 2, TURNOVER)])

        def marks():
            return self.client.get("/marks?ids=1-2026,2-2026,99-2026").json()

        # The list never reads documents itself. Opening the tender does.
        self.assertEqual(marks(), {})
        tender = self.client.get("/tenders/1-2026").json()
        self.assertEqual((marks()["1-2026"], tender["progress"]["conflicts"]), (tender["progress"], 1))
        with patch("tender_ai.services.marks.findings") as work:
            marks()
            work.assert_not_called()
        key = tender["facts"][0]["key"]
        url = f"/tenders/1-2026/checks/{key}"
        self.client.put(url, json={"result": "settled", "note": "The notice is right"})
        self.assertEqual((marks()["1-2026"]["conflicts"], marks()["1-2026"]["checked"]), (0, 1))
        self.client.delete(url)
        self.assertEqual(marks()["1-2026"]["conflicts"], 1)

    def test_an_expired_certificate_does_not_count(self):
        text = "6.1 REQUISITI DI IDONEITÀ PROFESSIONALE "
        text += "Possesso, a pena di esclusione, della certificazione UNI EN ISO 9001."
        with database() as db:
            replace_pages(db, "1-2026", [("1-2026", "docs/1-2026/a.pdf", 1, text)])

        def detail(expiry):
            company = {
                **profile(),
                "certifications": ["ISO 9001"],
                "certificate_expiry": {"ISO 9001": expiry},
            }
            company["past_contracts"] = [{"title": "Scuole", "ended": 2025, "amount_eur": 90000}]
            number = self.client.post("/companies", json={"profile": company}).json()["id"]
            tender = self.client.get("/tenders/1-2026", params={"company": number}).json()
            return next(item["detail"] for item in tender["fit_signals"] if item["name"] == "eligibility")

        self.assertNotIn("not in the profile", detail(day(1)[:10]))
        late = detail(day(-1)[:10])
        self.assertIn("Required but not in the profile: ISO 9001.", late)
        self.assertIn("Expired certifications: ISO 9001.", late)
        for wrong in (
            {"certificate_expiry": {"ISO 9001": "30/06/2027"}},
            {"past_contracts": [{"title": "x", "ended": "2025", "amount_eur": 1}]},
        ):
            body = {"profile": {**profile(), **wrong}}
            self.assertEqual(self.client.post("/companies", json=body).status_code, 422)

    def test_each_rule_is_compared_with_the_records_of_the_company(self):
        text = "6.1 REQUISITI DI IDONEITÀ PROFESSIONALE "
        text += "Possesso, a pena di esclusione, della certificazione UNI EN ISO 9001."
        with database() as db:
            replace_pages(db, "1-2026", [("1-2026", "docs/1-2026/a.pdf", 1, text)])
        company = {
            **profile(),
            "certifications": ["ISO 9001"],
            "certificate_expiry": {"ISO 9001": day(400)[:10]},
            "certificate_details": {
                "ISO 9001": {
                    "issuer": "DNV",
                    "number": "12",
                    "scope": "Servizi di pulizia",
                    "file": "iso.pdf",
                }
            },
        }
        number = self.client.post("/companies", json={"profile": company}).json()["id"]
        # It is read back from the database as it was typed.
        self.assertEqual(self.client.get("/companies").json()[0]["profile"], company)

        def tender():
            return self.client.get("/tenders/1-2026", params={"company": number}).json()

        found = tender()
        [check] = found["checks"]
        self.assertEqual((check["status"], check["document"], check["page"]), ("pass", "a.pdf", 1))
        self.assertIn("ISO 9001", check["excerpt"])
        self.assertEqual(check["key"], found["eligibility"][0]["key"])
        self.assertEqual(check["records"][0]["details"], ["Servizi di pulizia", "DNV", "12"])
        self.assertIn("Verify", found["checks_notice"])
        self.assertEqual(self.client.get("/tenders/1-2026").json()["checks"], [])

        body = {"profile": company, "tender_id": "1-2026"}
        [result] = self.client.post("/match", json=body).json()["results"]
        self.assertEqual((result["rule_counts"]["pass"], len(result["checks"])), (1, 1))
        result = self.client.post("/match", json={"profile": company}).json()["results"][0]
        self.assertEqual((result["rule_counts"]["pass"], result["checks"]), (1, []))

        # A rule that was read wrongly is not compared any more.
        self.client.put(
            f"/tenders/1-2026/checks/{check['key']}", json={"result": "wrong", "note": "Another lot"}
        )
        self.assertEqual(tender()["checks"], [])


# The tests of the parent class run in their own file.
for name in [name for name in dir(test_companies.CompanyTests) if name.startswith("test_")]:
    setattr(DailyUseTests, name, None)

if __name__ == "__main__":
    unittest.main()
