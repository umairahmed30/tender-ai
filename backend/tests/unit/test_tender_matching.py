"""Finding one TED tender in the lists of buyer portals. The titles come from real portals."""

import unittest

from tender_ai.collector import title_match


def notice(title, buyer, deadline, **more):
    return {
        "notice-title": {"ita": f"Italia – Servizi vari – {title}"},
        "buyer-name": {"ita": [buyer]},
        "deadline-receipt-tender-date-lot": [f"{deadline}+01:00"],
        **more,
    }


SCHOOL_BUS = notice(
    "SERVIZIO DI TRASPORTO SCOLASTICO CON MEZZO A TRAZIONE ELETTRICA - CPV: 60112000-6 DURATA: ANNI 10",
    "Comune di Alzate Brianza",
    "2027-03-01",
)
CADORAGO = "SERVIZIO TRASPORTO SCOLASTICO ED EXTRASCOLASTICO ANNI SCOLASTICI 2026/2027 DEL COMUNE DI CADORAGO"


class TenderMatchingTests(unittest.TestCase):
    def test_other_spellings_of_the_same_tender(self):
        cases = (
            # The portal shortens the title.
            (SCHOOL_BUS, "TRASPORTO SCOLASTICO 2027-2036", "COMUNE DI ALZATE BRIANZA", "01/03/2027 12:00"),
            # The portal moved the deadline first.
            (
                notice(
                    "FORNITURA DI PRODOTTI SENZA ZUCCHERO E SENZA GLUTINE SUDDIVISA IN 3 LOTTI",
                    "Milano Ristorazione S.p.A.",
                    "2027-01-22",
                ),
                "Fornitura di Prodotti senza zucchero e senza glutine suddivisa in 3 Lotti",
                "MILANO RISTORAZIONE S.P.A.",
                "25/01/2027 18:00",
            ),
            # Another office publishes it for the buyer.
            (
                notice(CADORAGO, "Comune di Cadorago", "2027-02-08"),
                CADORAGO,
                "COMUNE DI SARONNO",
                "08/02/2027",
            ),
            (
                notice("FORNITURA DI DRENAGGI", "A.O. Ordine Mauriziano Torino", "2027-02-15"),
                "FORNITURA DI DRENAGGI",
                "A.O. ORDINE MAURIZIANO TORINO",
                "15/02/2027",
            ),
        )
        for ted, title, buyer, deadline in cases:
            with self.subTest(title=title):
                self.assertEqual(title_match.pick(ted, [("found", title, buyer, deadline)]), "found")

    def test_other_tenders_are_refused(self):
        for title, buyer, deadline in (
            (CADORAGO, "COMUNE DI SARONNO", "08/02/2027"),
            ("MANUTENZIONE STRADE COMUNALI", "COMUNE DI ALZATE BRIANZA", "01/03/2027"),
            ("TRASPORTO SCOLASTICO 2027-2036", "COMUNE DI VERONA", "26/01/2027"),
        ):
            with self.subTest(title=title):
                self.assertIsNone(title_match.pick(SCHOOL_BUS, [("wrong", title, buyer, deadline)]))

    def test_two_equal_entries_are_left_to_a_person(self):
        row = ("TRASPORTO SCOLASTICO 2027-2036", "COMUNE DI ALZATE BRIANZA", "01/03/2027")
        self.assertIsNone(title_match.pick(SCHOOL_BUS, [("one", *row), ("two", *row)]))
        # The same entry can be found by two searches.
        self.assertEqual(title_match.pick(SCHOOL_BUS, [("one", *row), ("one", *row)]), "one")

    def test_useless_title_uses_the_lot(self):
        ted = notice("31/12/2029", "Civitas s.r.l.", "2027-01-18")
        ted["title-lot"] = {"ita": ["Servizio di assistenza domiciliare per anziani"]}
        self.assertEqual(title_match.search_words(ted), ["domiciliare", "assistenza", "anziani"])

    def test_search_words_keep_their_accents(self):
        ted = notice("AFFIDAMENTO SERVIZIO DI CONNETTIVITÀ DATI", "S.EC.AM.", "2027-02-05")
        self.assertEqual(title_match.search_words(ted), ["connettività", "dati"])


if __name__ == "__main__":
    unittest.main()
