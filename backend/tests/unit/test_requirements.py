"""Eligibility and penalty clauses in the wording buyers use."""

import unittest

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

    def test_minimums_in_a_lettered_list_of_lots(self):
        text = (
            "Fatturato globale maturato nei migliori tre anni degli ultimi cinque anni almeno pari a: "
            "a. Per il Lotto 1: € 1.500.000,00, I.V.A. esclusa; b. Per il Lotto 2: € 1.000.000,00, I.V.A. esclusa."
        )
        self.assertEqual(found(text)[0]["amounts"], ["1500000", "1000000"])

    def test_past_work_of_engineers(self):
        listed = (
            "Elenco di servizi di ingegneria e architettura espletati nei dieci anni antecedenti la data del "
            "bando, per un importo complessivo almeno pari a 1,5 volte l’importo stimato dei lavori."
        )
        self.assertEqual(
            describe(found(listed)[0]), "1.5 times the value stated in the clause, last 10 years"
        )
        # The same words introduce proof, which is not a requirement.
        self.assertEqual(found("Elenco dei servizi eseguiti negli ultimi tre anni, con date e importi."), [])
        both = found(listed, "Aver eseguito due servizi analoghi di importo complessivo pari a € 90.000,00")
        self.assertEqual([item["share"] for item in both], ["1.5", None])

    def test_value_described_as_that_of_the_tender(self):
        text = "Esecuzione negli ultimi dieci anni di forniture analoghe, per un importo complessivo pari a quello di gara."
        self.assertEqual(found(text)[0]["share"], "1")

    def test_part_of_the_value_is_shown_as_a_percentage(self):
        text = "Fatturato globale degli ultimi tre anni non inferiore al 2,5 per cento dell’investimento previsto."
        self.assertEqual(describe(found(text)[0]), "2.5% of the value stated in the clause, last 3 years")

    def test_average_turnover_is_marked(self):
        text = "Fatturato medio degli ultimi cinque anni non inferiore a € 450.000,00."
        self.assertEqual(describe(found(text)[0]), "€450,000.00, last 5 years, average per year")

    def test_total_limits_are_not_daily_penalties(self):
        for text in (
            "nel rispetto dell’importo massimo previsto per le penali pari al 20% (venti per cento) dell’importo",
            "il superamento del limite di applicazione delle penali al Contraente pari al 20% del valore",
        ):
            with self.subTest(text=text):
                self.assertEqual([(i["kind"], i["value"]) for i in found(text)], [("penalty_cap", "20%")])
        text = "oltre il tempo massimo di consegna, potrà applicare una penale pari al 10% sul valore della merce"
        self.assertEqual([item["kind"] for item in found(text)], ["penalty_rate"])

    def test_penalty_with_a_comma_before_the_unit(self):
        text = "è prevista una penale pecuniaria, per ogni giorno di ritardo pari a € 70,00 oltre alle spese"
        self.assertEqual(describe(found(text)[0]), "€70 per day")

    def test_fine_for_untraceable_payments_is_ignored(self):
        text = "sarà applicata una penale nella misura del 10% del valore di ogni singola movimentazione finanziaria"
        self.assertEqual(found(text), [])

    def test_register_that_is_not_needed(self):
        text = HEADING + "L’iscrizione nel Registro delle imprese non è richiesta quando non è dovuta."
        self.assertEqual(found(text), [])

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
