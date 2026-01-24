import copy
import json
import re
import unittest

from tender_ai.extraction.requirements import find_requirements
from tender_ai.matching.requirement_checks import NOTICE, TEXTS, compare, count, tender_facts
from tender_ai.matching.services import validate_profile

TENDER = tender_facts(
    title="Servizio di pulizia delle scuole",
    codes=["90911200"],
    value=1_000_000,
    published="2026-12-01",
    deadline="2027-01-20 12:00",
    today="2026-12-30",
)


def rule(kind="similar_work", **change):
    base = dict(kind=kind, title="Rule", amounts=[], share="", period="", notes=[], source="docs/1/a.pdf")
    return {**base, "page": 4, "excerpt": "Testo della clausola", **change}


def contract(title="Scuole", amount=200_000, **change):
    base = dict(title=title, ended=2025, amount_eur=amount, start="2024-02-01", end="2025-06-30")
    return {**base, "services": ["Cleaning"], "role": "sole", **change}


def company(**change):
    return {"name": "Rossi", "services": {"Cleaning": ["pulizia"]}, **change}


class CheckTests(unittest.TestCase):
    def check(self, item, profile, tender=TENDER):
        validate_profile(profile)
        [found] = compare([item], profile, tender)
        # The place of the rule is always there, and nobody is called eligible.
        self.assertEqual((found["document"], found["page"], found["excerpt"]), ("a.pdf", 4, item["excerpt"]))
        self.assertNotRegex(found["detail"].lower(), r"eligib|complian|\bqualif|\{\d")
        return found

    def test_missing_company_data_never_passes(self):
        for item in (
            rule(amounts=["1"]),
            rule("turnover", amounts=["1"], period="last 3 years"),
            rule("certificate", title="ISO 9001", use="required"),
            rule("soa", title="SOA OG1, class II"),
            rule("registration", title="Business register"),
            rule("insurance", title="Insurance"),
        ):
            with self.subTest(kind=item["kind"]):
                self.assertEqual(self.check(item, company())["status"], "unknown")

    def test_certificates_need_a_date_and_a_matching_scope(self):
        item = rule("certificate", title="ISO 9001", use="required")

        def status(day="2027-06-30", scope="Servizi di pulizia e sanificazione"):
            profile = company(
                certifications=["UNI EN ISO 9001"],
                certificate_expiry={"UNI EN ISO 9001": day} if day else {},
                certificate_details={"UNI EN ISO 9001": {"scope": scope, "issuer": "DNV", "file": "iso.pdf"}},
            )
            found = self.check(item, profile)
            self.assertEqual(found["records"][0]["file"], "iso.pdf")
            return found["status"]

        self.assertEqual(status(), "pass")
        self.assertEqual(status(day="2026-12-29"), "fail")
        self.assertEqual(status(day="2027-01-19"), "review")
        self.assertEqual(status(day=""), "review")
        self.assertEqual(status(scope=""), "review")
        self.assertEqual(status(scope="Progettazione software"), "review")
        other = company(certifications=["ISO 14001"], certificate_expiry={"ISO 14001": "2027-06-30"})
        self.assertEqual(self.check(item, other)["status"], "review")

    def test_a_works_qualification_needs_its_class(self):
        def status(asked, held):
            name = f"SOA {held}"
            profile = company(certifications=[name], certificate_expiry={name: "2028-01-01"})
            return self.check(rule("soa", title=f"SOA {asked}"), profile)["status"]

        self.assertEqual(status("OG1, class II", "OG1 class III"), "pass")
        self.assertEqual(status("OG1, class III BIS", "OG 1 III"), "review")
        self.assertEqual(status("OG1, class II", "OG11 class V"), "review")
        self.assertEqual(status("OG1, class II", "OG1"), "review")

    def test_similar_work_passes_only_when_every_reading_does(self):
        def status(contracts, **change):
            asked = {"amounts": ["150000"], "period": "last 3 years", **change}
            return self.check(rule(**asked), company(past_contracts=contracts))["status"]

        self.assertEqual(status([contract()]), "pass")
        # Together they are enough, but the rule may mean one contract.
        self.assertEqual(status([contract(amount=100_000), contract("B", 90_000)]), "review")
        self.assertEqual(status([contract(amount=100_000)]), "fail")
        # Another kind of work, too old, or not known well enough.
        self.assertEqual(status([contract(services=["Catering and canteens"])]), "fail")
        self.assertEqual(status([contract(ended=2020, start="2019-01-01", end="2020-12-31")]), "fail")
        self.assertEqual(status([contract(services=[], cpv=[])]), "review")
        self.assertEqual(status([contract(start="", end="")]), "review")
        self.assertEqual(status([contract(start="2022-01-01")]), "review")
        self.assertEqual(status([contract(role="subcontractor")]), "review")
        self.assertEqual(status([contract(services=[], cpv=["90910000"])]), "pass")
        # A contract that still runs has not been finished.
        self.assertEqual(status([contract(ended=2027, end="2027-05-01")]), "review")

    def test_similar_work_counts_contracts_lots_and_shares(self):
        two = [contract(), contract("B", 90_000)]
        profile = company(past_contracts=two)
        number = {"period": "last 3 years", "notes": ["at least 2 contract(s)"]}
        self.assertEqual(self.check(rule(**number), profile)["status"], "pass")
        self.assertEqual(self.check(rule(**number), company(past_contracts=two[:1]))["status"], "fail")
        lots = rule(amounts=["100000", "900000"], period="last 3 years")
        self.assertIn("some lots only", self.check(lots, profile)["detail"])
        share = self.check(rule(share="0.5", period="last 3 years"), profile)
        self.assertEqual((share["status"], share["values"][0]["value"]), ("review", "500000"))
        unknown_value = {**TENDER, "value": None}
        self.assertEqual(self.check(rule(share="0.5"), profile, unknown_value)["status"], "review")

    def test_turnover(self):
        years = {"2025": 500_000, "2024": 400_000, "2023": 300_000}

        def status(turnover=years, **change):
            asked = {"amounts": ["900000"], "period": "best 3 of the last 3 years", **change}
            profile = company(annual_turnover_eur_ex_vat=turnover)
            return self.check(rule("turnover", **asked), profile)["status"]

        self.assertEqual(status(), "pass")
        self.assertEqual(status(amounts=["1300000"]), "fail")
        self.assertEqual(status(amounts=["900000", "2000000"]), "review")
        self.assertEqual(status({"2025": 5_000_000}), "review")
        self.assertEqual(
            status(amounts=["400000"], period="last 3 years", notes=["average per year"]), "pass"
        )
        self.assertEqual(status(amounts=["300000"], period="last 3 years"), "pass")
        self.assertEqual(status(amounts=["350000"], period="last 3 years"), "review")
        # Without a period nobody knows which years count.
        self.assertEqual(status(amounts=["100000"], period=""), "review")
        self.assertEqual(status(excerpt="Fatturato specifico minimo"), "review")
        # When the newest accounts are not approved yet, the years before them count.
        self.assertEqual(status({**years, "2022": 100_000}), "review")

    def test_rules_that_ask_nothing_and_points(self):
        none = self.check(rule("turnover", none=True, title="No minimum"), company())
        self.assertEqual(none["status"], "pass")
        points = rule("certificate", title="SA 8000", use="points")
        found = compare([points, rule("penalty_rate", value="1‰", unit="day")], company(), TENDER)
        self.assertEqual([item["optional"] for item in found], [True])
        self.assertEqual(count(found), dict.fromkeys(("pass", "fail", "review", "unknown"), 0))

    def test_works_with_the_rules_read_from_a_document(self):
        text = (
            "6.3 REQUISITI DI CAPACITÀ TECNICA E PROFESSIONALE. Il concorrente deve aver eseguito negli "
            "ultimi tre anni servizi analoghi di importo complessivo minimo pari a € 150.000,00. "
            "Possesso, a pena di esclusione, della certificazione UNI EN ISO 9001."
        )
        items = find_requirements([("docs/1/a.pdf", 4, text)])
        before = copy.deepcopy(items)
        found = compare(items, company(past_contracts=[contract()]), TENDER)
        self.assertEqual({item["kind"] for item in found}, {"similar_work", "certificate"})
        self.assertEqual(items, before)
        json.dumps(found)

    def test_wording(self):
        self.assertIn("Verify", NOTICE)
        for text in TEXTS.values():
            self.assertFalse(re.search(r"eligible|compliant|ready|qualif", text, re.I), text)


class RecordTests(unittest.TestCase):
    def test_wrong_records_are_refused_and_old_ones_accepted(self):
        validate_profile(company(past_contracts=[{"title": "A", "ended": 2024, "amount_eur": 1}]))
        certificate = {"certifications": ["ISO"], "certificate_expiry": {"ISO": "2026-01-01"}}
        for wrong in (
            {"past_contracts": [contract(start="2025-13-01")]},
            {"past_contracts": [contract(start="2025-07-01")]},
            {"past_contracts": [contract(ended=2024)]},
            {"past_contracts": [contract(role="boss")]},
            {"past_contracts": [contract(cpv="9091")]},
            {"past_contracts": [contract(buyer="x" * 301)]},
            {**certificate, "certificate_details": {"ISO": {"issued": "2026-02-01"}}},
            {**certificate, "certificate_details": {"ISO": {"scope": 3}}},
            {**certificate, "certificate_details": ["ISO"]},
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                validate_profile(company(**wrong))


if __name__ == "__main__":
    unittest.main()
