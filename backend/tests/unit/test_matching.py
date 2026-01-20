import sqlite3
import unittest

from tender_ai.matching.engine import evaluate_database, evaluate_notice
from tender_ai.matching.services import validate_profile
from tender_ai.matching.turnover import best_three, parse_requirement, turnover_signal

TURNOVER_CLAUSE = (
    "Fatturato globale maturato nei migliori tre anni degli ultimi cinque "
    "precedenti a quello in cui è stata pubblicata la gara almeno pari € "
    "{amount} IVA esclusa."
)


def profile(amount=250000, regions=("Calabria",)):
    return {
        "name": "Test staffing agency",
        "annual_turnover_eur_ex_vat": {str(year): amount for year in range(2021, 2026)},
        "services": {"Staffing": ["somministrazione di lavoro", "temporary staff"]},
        "cpv_prefixes": ["796"],
        "regions": list(regions),
    }


def tender(title="Servizi di somministrazione di lavoro", **overrides):
    value = {
        "tender_id": "T-2026",
        "title": title,
        "buyer": "Comune",
        "publication_date": "2026-12-01",
        "notice": {"deadline-receipt-tender-date-lot": ["2027-01-11T12:00:00+01:00"]},
        "cpv": "79620000",
        "place": "ITF61",
        "documents": 2,
    }
    value.update(overrides)
    return value


class MatchingTests(unittest.TestCase):
    def test_whole_country_place_is_not_outside_the_region(self):
        from tender_ai.matching.engine import region_signal

        for place in (["ITA"], ["anyw"], ["anyw-eea"], ["ITA", "anyw"]):
            with self.subTest(place=place):
                result = region_signal({"regions": ["Lazio"]}, {"place": place}, "", "", {})
                self.assertEqual(result["status"], "review")
        for place, status in ((["ITF33", "ITA"], "fail"), (["ITI43", "ITA"], "pass"), (["DE"], "fail")):
            with self.subTest(place=place):
                result = region_signal({"regions": ["Lazio"]}, {"place": place}, "", "", {})
                self.assertEqual(result["status"], status)

    def test_buyer_region_does_not_override_performance_code(self):
        from tender_ai.matching.engine import region_signal

        result = region_signal(
            {"regions": ["Lombardia"]},
            {"place": ["ITF6"]},
            "Tender in Calabria",
            "Lombardia Regional Authority",
            {},
        )
        self.assertEqual(result["status"], "fail")

    def test_turnover_excludes_current_year_and_requires_full_history(self):
        history = {str(y): y for y in range(2020, 2027)}
        self.assertEqual([year for _, year in best_three(history, 2026)], [2025, 2024, 2023])
        del history["2021"]
        with self.assertRaises(ValueError):
            best_three(history, 2026)

    def test_parse_requirement_found_conflict_and_unknown(self):
        pages = [("docs/disciplinare.pdf", 13, TURNOVER_CLAUSE.format(amount="200.000,00"))]
        found = parse_requirement(pages)
        self.assertEqual(found["status"], "found")
        self.assertEqual(str(found["minimum"]), "200000.00")
        self.assertEqual(found["clause"]["page"], 13)

        conflict = parse_requirement(
            [
                *pages,
                ("docs/bando.pdf", 2, TURNOVER_CLAUSE.format(amount="250.000,00")),
            ]
        )
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(parse_requirement([("docs/x.pdf", 1, "Nessun requisito")])["status"], "unknown")

        # A real notice uses "3 anni migliori anche non consecutivi"; the narrow
        # rule must not guess and must leave it for human review.
        variant = (
            "un importo minimo, anche cumulato, pari a € 1.500.000,00 IVA esclusa "
            "(sommatoria dei 3 anni migliori anche non consecutivi)"
        )
        self.assertEqual(parse_requirement([("docs/bando.pdf", 10, variant)])["status"], "unknown")

    def test_turnover_signal_compares_best_three_years(self):
        pages = [("docs/disciplinare.pdf", 13, TURNOVER_CLAUSE.format(amount="700.000,00"))]
        passing = turnover_signal(profile(amount=250000), pages, "2026-12-01")
        self.assertEqual(passing["status"], "pass")
        self.assertIn("750,000.00", passing["detail"])
        failing = turnover_signal(profile(amount=100000), pages, "2026-12-01")
        self.assertEqual(failing["status"], "fail")

    def test_evaluate_notice_shortlists_relevant_open_tender(self):
        pages = [
            ("docs/disciplinare.pdf", 13, TURNOVER_CLAUSE.format(amount="200.000,00")),
            ("docs/disciplinare.pdf", 4, "Iscrizione nel registro delle imprese obbligatoria."),
        ]
        result = evaluate_notice(tender(), profile(), pages, today="2026-12-17")
        self.assertEqual(result["decision"], "shortlist")
        self.assertGreaterEqual(result["score"], 90)
        signals = {signal["name"]: signal for signal in result["signals"]}
        self.assertEqual(signals["services"]["status"], "pass")
        self.assertEqual(signals["cpv"]["status"], "pass")
        self.assertEqual(signals["region"]["status"], "pass")
        self.assertEqual(signals["deadline"]["status"], "pass")
        self.assertEqual(signals["turnover"]["status"], "pass")
        self.assertEqual(signals["eligibility"]["status"], "review")
        self.assertTrue(signals["turnover"]["evidence"][0]["label"].endswith("disciplinare.pdf, p. 13"))

    def test_evaluate_notice_terminal_decisions(self):
        pages = [("docs/disciplinare.pdf", 13, TURNOVER_CLAUSE.format(amount="200.000,00"))]
        expired = evaluate_notice(tender(), profile(), pages, today="2027-02-01")
        self.assertEqual(expired["decision"], "expired")
        self.assertEqual(
            {signal["name"]: signal["status"] for signal in expired["signals"]}["deadline"], "fail"
        )

        ineligible = evaluate_notice(tender(), profile(amount=10000), pages, today="2026-12-17")
        self.assertEqual(ineligible["decision"], "ineligible")

        outside = evaluate_notice(tender(), profile(regions=("Lombardia",)), pages, today="2026-12-17")
        self.assertEqual(outside["decision"], "outside_region")

        unrelated = evaluate_notice(
            tender(title="Trasporto passeggeri", cpv="60100000"),
            profile(),
            [],
            today="2026-12-17",
        )
        self.assertEqual(unrelated["decision"], "reject")

    def test_validate_profile_checks_optional_lists(self):
        validate_profile(profile())
        with self.assertRaises(ValueError):
            validate_profile({**profile(), "cpv_prefixes": "796"})
        with self.assertRaises(ValueError):
            validate_profile({**profile(), "regions": [""]})
        for turnover in ("abc", {"2025": "200000"}, {"2025": -1}, {"2025": float("nan")}):
            with self.assertRaises(ValueError):
                validate_profile({**profile(), "annual_turnover_eur_ex_vat": turnover})

    def test_evaluate_database_reads_columns_and_pages(self):
        db = sqlite3.connect(":memory:")
        db.execute(
            "CREATE TABLE tenders (tender_id TEXT PRIMARY KEY, title TEXT, buyer TEXT, "
            "publication_date TEXT, raw_path TEXT, local_paths TEXT, cpv_codes TEXT, "
            "place_of_performance TEXT)"
        )
        db.execute("CREATE TABLE document_pages (tender_id TEXT, path TEXT, page INTEGER, text TEXT)")
        db.execute(
            "INSERT INTO tenders VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "T-2026",
                "Servizi di somministrazione di lavoro",
                "Comune",
                "2026-12-01",
                None,
                '["docs/disciplinare.pdf"]',
                '["79620000"]',
                '["ITF61"]',
            ),
        )
        db.execute(
            "INSERT INTO document_pages VALUES (?, ?, ?, ?)",
            ("T-2026", "docs/disciplinare.pdf", 13, TURNOVER_CLAUSE.format(amount="200.000,00")),
        )
        results = evaluate_database(db, profile(), tender_id="T-2026", today="2026-12-17")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["decision"], "shortlist")


if __name__ == "__main__":
    unittest.main()
