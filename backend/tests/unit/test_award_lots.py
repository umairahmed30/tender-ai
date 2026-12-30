import unittest

from tender_ai.database.notices import notice_lots
from tender_ai.extraction.award import find_award
from tender_ai.extraction.extract import amount_key
from tender_ai.extraction.key_facts import compare, notice_answers
from tender_ai.extraction.lots import find_lots, unclear

FILE = "docs/1/disciplinare.pdf"
POINTS = """La valutazione è effettuata in base ai seguenti punteggi
                              PUNTEGGIO MASSIMO
   Offerta tecnica                   {}
   Offerta economica                 {}
   TOTALE                            {}
"""


def award(*texts):
    return find_award([(FILE, number, text) for number, text in enumerate(texts, 1)])


def lots(*texts):
    return find_lots([(FILE, number, text) for number, text in enumerate(texts, 1)])


class AwardTests(unittest.TestCase):
    def test_method_points_and_lowest_score_with_their_page(self):
        text = "L'appalto è aggiudicato sulla base del miglior rapporto qualità/prezzo. " + POINTS.format(
            70, 30, 100
        )
        lowest = "È prevista una soglia minima di sbarramento pari a 42 punti per il punteggio tecnico."
        found = award("Indice", text, lowest)
        self.assertEqual(
            [(item["detail"], item["page"], item["unclear"]) for item in found],
            [
                ("Best quality and price", 2, False),
                ("70 points for quality, 30 for price", 2, False),
                ("42 points", 3, False),
            ],
        )
        self.assertIn("Offerta tecnica 70 Offerta economica 30 TOTALE 100", found[1]["excerpt"])

    def test_points_that_do_not_add_up_are_left_out(self):
        self.assertEqual(award(POINTS.format(70, 20, 100)), [])
        self.assertEqual(award("Offerta tecnica 70"), [])
        self.assertEqual(len(award("Punteggio tecnico (PT) 80\nPunteggio economico (PE) 20")), 1)

    def test_two_answers_are_both_kept_and_marked(self):
        found = award(POINTS.format(70, 30, 100), POINTS.format(80, 20, 100))
        self.assertEqual([item["unclear"] for item in found], [True, True])
        found = award(
            "I lotti 1 e 2 sono aggiudicati con il criterio del miglior rapporto qualità/prezzo.",
            "Il lotto 3 è aggiudicato con il criterio del minor prezzo.",
        )
        self.assertEqual({item["detail"] for item in found}, {"Best quality and price", "Lowest price"})
        self.assertTrue(all(item["unclear"] for item in found))

    def test_a_method_named_for_other_cases_does_not_count(self):
        self.assertEqual(
            award("Il RUP decide nelle procedure aggiudicate con il criterio del minor prezzo."), []
        )
        self.assertEqual(award("Pmin = prezzo più basso offerto in gara"), [])


class LotTests(unittest.TestCase):
    TABLE = """Lotto Voci di costo                                  Importi
{}     Importo a base d'asta, I.V.A. esclusa         € {}
      Valore globale stimato del lotto I.V.A. esclusa
                                                    € {}
"""

    def test_amounts_of_each_lot_also_across_pages(self):
        first = self.TABLE.format(1, "100.000,00", "120.000,00") + "\n".join(
            self.TABLE.format(2, "10.000,00", "").splitlines()[:2]
        )
        found = lots(first, "Valore globale stimato del lotto I.V.A. esclusa   € 12.000,00")
        self.assertEqual([lot["lot"] for lot in found], [1, 2])
        values = [(a["name"], a["value"], a["page"]) for a in found[1]["amounts"]]
        self.assertEqual(values, [("Starting price", "10000.00", 1), ("Estimated value", "12000.00", 2)])
        self.assertIn("Lotto 2", found[1]["amounts"][1]["excerpt"])

    def test_different_amounts_for_one_lot_are_both_kept(self):
        found = lots(
            self.TABLE.format(1, "1.000,00", "2.000,00") + self.TABLE.format(2, "1.000,00", "2.000,00"),
            self.TABLE.format(1, "1.000,00", "3.000,00"),
        )
        self.assertEqual([unclear(lot["amounts"]) for lot in found], [True, False])

    def test_deadline_only_when_the_line_names_the_lot(self):
        text = (
            "Lotto 1: termine per la presentazione delle offerte 10/02/2027 ore 12:00\n"
            "Lotto 2 - CIG BD1E6FA30C\n"
            "Termine per la presentazione delle offerte 20/02/2027 ore 12:00"
        )
        found = lots(text)
        self.assertEqual([d["value"] for d in found[0]["deadlines"]], ["2027-02-10 12:00"])
        self.assertEqual((found[1]["deadlines"], found[1]["cig"]), ([], "BD1E6FA30C"))

    def test_amounts_that_are_not_prices_and_single_lots_are_left_out(self):
        self.assertEqual(lots("Lotto 1 garanzia provvisoria € 200,00\nLotto 2 contributo € 77,00"), [])
        self.assertEqual(lots(self.TABLE.format(1, "1.000,00", "2.000,00")), [])
        listed = lots("Lotto   Oggetto   Importo\nLotto 1 Pulizia € 5.000,00\nLotto 2 Mensa € 7.000,00")
        self.assertEqual([lot["amounts"][0]["value"] for lot in listed], ["5000.00", "7000.00"])

    def test_official_lots_are_joined_only_when_the_lists_match(self):
        notice = {"title-lot": {"ita": ["A", "B"]}, "estimated-value-lot": ["10", "20"]}
        self.assertEqual([lot["value"] for lot in notice_lots(notice)], ["10", "20"])
        notice["estimated-value-lot"] = ["10"]
        self.assertEqual([lot["value"] for lot in notice_lots(notice)], [None, None])
        self.assertEqual(notice_lots({"title-lot": {"ita": ["A"]}}), [])
        ready = [dict(title="A", cig="X", value="1.00", deadline=None)] * 2
        self.assertEqual(notice_lots({"lots": ready}), ready)


class ContractValueTests(unittest.TestCase):
    def values(self, *texts):
        return notice_answers([(FILE, n, text) for n, text in enumerate(texts, 1)])["contract_value"]

    def test_whole_maximum_over_several_lines(self):
        text = (
            "L'importo complessivo massimo (comprensivo delle opzioni di gara), stimato per la presente gara ex art 14\n"
            "comma 4 D. Lgs n. 36/2023 ammonta a € 1.887.080,00 Iva esclusa"
        )
        found = self.values(
            "Considerato l'importo della base d'asta contrattuale pari a € 1.088.700,00", text
        )
        self.assertEqual((found[0]["value"], found[0]["page"]), (str(amount_key("€ 1.887.080,00")), 2))
        guarantee = "L'importo complessivo massimo della garanzia ammonta a € 5.000,00"
        self.assertEqual(self.values(guarantee), [])
        # The price of one lot is kept as an amount, but never as the value of the whole tender.
        lot = self.values("L'importo complessivo massimo del lotto 2 ammonta a € 5.000,00")
        self.assertEqual(compare({"contract_value": lot})[1]["state"], "missing")

    def state(self, *quotes, value=None):
        found = [dict(value=v, quote=q, source=FILE, page=1) for v, q in quotes]
        return next(
            f for f in compare({"contract_value": found}, value=value) if f["field"] == "contract_value"
        )

    def test_a_lot_is_not_the_whole_and_other_values_are_listed(self):
        lot = ("184500.00", "Valore globale stimato del lotto € 184.500,00")
        self.assertEqual(self.state(lot)["state"], "missing")
        fact = self.state(
            lot, ("100", "Valore globale stimato € 100"), ("200", "valore complessivo stimato € 200")
        )
        self.assertEqual((fact["answer"]["value"], [o["value"] for o in fact["others"]]), ("100", ["200"]))
        self.assertEqual(self.state(("100", "Valore globale stimato € 100"), value=100.0)["others"], [])


if __name__ == "__main__":
    unittest.main()
