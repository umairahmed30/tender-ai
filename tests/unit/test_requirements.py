"""Eligibility and penalty clauses in the wording buyers use."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.evaluation.requirements import score
from tender_ai.extraction.requirements import describe, find_requirements
from tender_ai.matching.eligibility import eligibility_signal
from tender_ai.matching.turnover import turnover_signal

HEADING = "6.1 REQUISITI DI IDONEITÀ PROFESSIONALE "
TURNOVER = (
    "a) Fatturato globale maturato nei migliori tre anni degli ultimi cinque anni precedenti "
    "a quello di indizione della procedura non inferiore a € 600.000,00 IVA esclusa. La comprova del requisito"
)


def found(*texts):
    return find_requirements([("docs/d.pdf", number, text) for number, text in enumerate(texts, 1)])


def profile(amount, **extra):
    years = {str(year): amount for year in range(2021, 2026)}
    return {"name": "Test", "annual_turnover_eur_ex_vat": years, **extra}


class RequirementTests(unittest.TestCase):
    def test_turnover_and_similar_work(self):
        work = (
            "Aver eseguito negli ultimi dieci anni almeno n. 3 servizi analoghi "
            "di importo complessivo minimo pari a 1.336.988,36 €. L’elenco"
        )
        turnover, similar = found(TURNOVER, work)
        self.assertEqual((turnover["amounts"], turnover["page"]), (["600000"], 1))
        self.assertEqual(similar["amounts"], ["1336988.36"])
        self.assertEqual(describe(similar), "€1,336,988.36, last 10 years, at least 3 contract(s)")

    def test_share_of_the_contract_value(self):
        text = TURNOVER.replace(
            "non inferiore a € 600.000,00", "almeno pari al doppio del valore stimato dell’appalto"
        )
        self.assertEqual(found(text)[0]["share"], "2")

    def test_minimum_for_each_lot(self):
        text = "Fatturato globale minimo non inferiore: ad € 10.000,00 per il Lotto 1; ad € 20.000,00 per il Lotto 2."
        self.assertEqual(found(text)[0]["amounts"], ["10000", "20000"])

    def test_nothing_required_is_reported(self):
        items = found("6.2 REQUISITI DI CAPACITÀ ECONOMICA E FINANZIARIA Non richiesti. 6.3 REQUISITI")
        self.assertTrue(items[0]["none"])

    def test_rules_about_groups_and_blank_forms_are_ignored(self):
        self.assertEqual(
            found("Il requisito relativo al fatturato globale di almeno € 600.000,00 è del gruppo."), []
        )
        self.assertEqual(found("Fatturato globale pari a € ____________ nei migliori tre anni"), [])

    def test_certificate_use(self):
        discount = "Riduzione del 30% in caso di possesso della certificazione UNI EN ISO 9001."
        required = HEADING + "Possesso, a pena di esclusione, della certificazione UNI EN ISO 9001."
        points = "Possesso della certificazione UNI EN ISO 14001: 3 punti"
        self.assertEqual(found(discount), [])
        self.assertEqual(found(required)[0]["use"], "required")
        self.assertEqual(found(points)[0]["use"], "points")
        self.assertEqual(found(HEADING + "certificazione obbligatoria norma ISO 2631-1"), [])

    def test_penalties(self):
        text = (
            "Le penali sono calcolate in misura giornaliera compresa tra lo 0,5 per mille e l'1,5 per mille "
            "dell’ammontare netto contrattuale e non possono superare, complessivamente, il 10 per cento."
        )
        values = {item["kind"]: item["value"] for item in found(text)}
        self.assertEqual(values, {"penalty_rate": "0.5–1.5‰", "penalty_cap": "10%"})
        daily = found("Si applica una penale di € 200,00 per ogni giorno di ritardo.")
        self.assertEqual(describe(daily[0]), "€200 per day")

    def test_other_fines_and_guarantee_release_are_ignored(self):
        self.assertEqual(
            found("informativa antimafia interdittiva, una penale nella misura del 10% del valore"), []
        )
        self.assertEqual(found("penali. La garanzia è svincolata nel limite massimo del 20 per cento"), [])

    def test_decimal_point_and_units_of_neighbours(self):
        text = "penale giornaliera pari allo 0.5 per mille dell'importo"
        self.assertEqual(describe(found(text)[0]), "0.5‰ per day")
        text = (
            "penale di € 200,00 per ogni giorno di ritardo; penale di € 300,00 in caso di rifiuto; "
            "penale dello 0,3 per mille per ogni 15 minuti; penale di € 900,00 per evento"
        )
        units = {item["value"]: item["unit"] for item in found(text)}
        self.assertEqual(units, {"€200": "day", "€300": "", "0.3‰": "15 minutes", "€900": ""})

    def test_integrity_pact_is_skipped(self):
        text = "PATTO DI INTEGRITÀ tra le parti. In caso di violazione si applica una penale pari a € 900,00."
        self.assertEqual(found(text), [])
        self.assertEqual(len(found("INDICE " + text.replace(". In", "." + " altro" * 150 + ". In"))), 1)

    def test_clause_across_two_pages(self):
        items = found("Le penali non possono comunque", "superare il 10% dell’importo contrattuale")
        self.assertEqual([(item["value"], item["page"]) for item in items], [("10%", 1)])

    def test_shortfall_warns_without_excluding(self):
        pages = [("docs/d.pdf", 1, TURNOVER)]
        self.assertEqual(turnover_signal(profile(200000), pages, "2026-12-01")["status"], "pass")
        low = turnover_signal(profile(100000), pages, "2026-12-01")
        self.assertEqual(low["status"], "review")
        self.assertIn("May not qualify alone", low["detail"])

    def test_missing_certificate_is_named(self):
        pages = [
            ("docs/d.pdf", 1, HEADING + "Possesso, a pena di esclusione, della certificazione ISO 9001.")
        ]
        self.assertIn("not in the profile: ISO 9001", eligibility_signal(pages, profile(1))["detail"])
        held = eligibility_signal(pages, profile(1, certifications=["UNI EN ISO 9001:2015"]))
        self.assertNotIn("not in the profile", held["detail"])

    def test_score(self):
        items = found(TURNOVER)
        self.assertEqual(score(["600000", 1], items), "correct")
        self.assertEqual(score(["600000", 9], items), "correct, other page")
        self.assertEqual(score(["x1 or 600000", 1], items), "correct")
        self.assertEqual(score(["1", 1], items), "wrong")
        self.assertEqual(score(["1", 1], []), "missing")
        self.assertEqual((score(None, items), score(None, [])), ("unexpected", "correct absence"))


if __name__ == "__main__":
    unittest.main()
