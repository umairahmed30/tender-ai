"""Past results and early notices, with the layouts that ANAC and TED returned in December 2026."""

import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

from tender_ai.anac import market, notices
from tender_ai.api.app import create_app
from tender_ai.database.connection import database
from tests.integration.test_companies import profile

TODAY = date.today()


def day(days):
    return (TODAY + timedelta(days=days)).isoformat()


def lot(cig="B000000001", estimated=100_000, price=80_000, winners=(("ALFA SRL", "01234567890"),), **extra):
    offer = {"importo": price, "soggetti": [{"denominazione": n, "codice_fiscale": c} for n, c in winners]}
    return {
        "tipo_oggetto": "aggiudicazione",
        "cig": cig,
        "descrizione": f"Pulizia lotto {cig}",
        "cpv": "Servizi di pulizia",
        "valore_complessivo_stimato": estimated,
        "valore_offerta_vincente": price,
        "accordo_quadro": "Nulla",
        "luogo_nuts": "Milano",
        "aggiudicatari": [offer] if winners else [],
        **extra,
    }


def entry(number, lots=(), published=-1, buyer="Comune di Prova", ted=None, kind="RISULTATI", closing=None):
    link = ted and f"https://ted.europa.eu/udl?uri=TED:NOTICE:{ted}:TEXT:IT:HTML"
    return {
        "idAvviso": f"notice-{number}",
        "idAppalto": f"procedure-{number.split('.')[0]}",
        "tipologia": kind,
        "dataPubblicazione": f"{day(published)}T07:00:00.975+00:00",
        "dataScadenza": closing,
        "oscurato": False,
        "templates": [
            {
                "lingua": "it",
                "template": {
                    "metadata": {"titolo": None, "descrizione": f"Servizio {number}", "link_eform_ted": link},
                    "sections": [
                        {
                            "name": "SEZ. A - Committente",
                            "fields": {
                                "soggetti_sa": [
                                    {"codice_fiscale": "00000000001", "denominazione_amministrazione": buyer}
                                ]
                            },
                        },
                        {
                            "name": "SEZ. B - Dati Generali",
                            "fields": {"documenti_di_gara_link": "https://a.it/1"},
                        },
                        {"name": "SEZ. C - Oggetto", "items": list(lots)},
                    ],
                },
            }
        ],
    }


def ted(number="5-2026", **change):
    return {
        "publication-number": number,
        "publication-date": f"{day(-2)}+01:00",
        "procedure-identifier": f"ted-{number}",
        "notice-title": {"ita": "Italia – Servizi di pulizia – Pulizia uffici"},
        "buyer-name": {"ita": ["COMUNE DI PROVA"]},
        "classification-cpv": ["90910000"],
        "place-of-performance": ["ITC4C", "ITA"],
        "result-lot-identifier": ["LOT-0001"],
        "winner-name": {"ita": ["BETA SPA"]},
        "winner-identifier": ["09876543210"],
        "result-value-notice": "500000.00",
        "tender-value": ["450000.00"],
        "estimated-value-lot": ["600000.00"],
        "received-submissions-type-code": ["tenders"],
        "received-submissions-type-val": ["4"],
        "contract-conclusion-date": [f"{day(-10)}+01:00"],
        "duration-period-value-lot": ["3"],
        "duration-period-unit-lot": ["MONTH"],
        **change,
    }


class ConvertTests(unittest.TestCase):
    def test_every_lot_keeps_its_winner_price_and_page(self):
        [first, second] = market.results(
            entry("1", [lot(), lot("B000000002"), lot("B000000003", winners=())])
        )
        self.assertEqual((first["lot"], second["lot"]), ("B000000001", "B000000002"))
        self.assertEqual((first["estimated"], first["price"], first["cpv"]), (100_000, 80_000, "90910000"))
        self.assertTrue(first["url"].endswith("/esiti/notice-1"))
        self.assertEqual(first["winners"][0]["members"][0]["name"], "ALFA SRL")

    def test_private_persons_are_not_named(self):
        [row] = market.results(entry("1", [lot(winners=[("Rossi Maria", "RSSMRA80A41F205X")])]))
        self.assertNotIn("Rossi", json.dumps(row))
        self.assertNotIn("RSSMRA", json.dumps(row))
        self.assertTrue(row["winners"][0]["members"][0]["person"])

    def test_ted_gives_the_end_of_the_contract(self):
        row = market.ted_result(ted())
        self.assertEqual(
            (row["price"], row["estimated"], row["offers"], row["ends_from"]),
            (450000, 600000, 4, "calculated"),
        )
        self.assertEqual(row["title"], "Pulizia uffici")
        stated = market.ted_result(ted(**{"contract-duration-end-date-lot": ["2028-08-31+02:00"]}))
        self.assertEqual((stated["ends"], stated["ends_from"]), ("2028-08-31", "stated"))
        self.assertEqual(market._add_time("2026-01-31", "1", "MONTH"), "2026-02-28")
        self.assertEqual(market._add_time("2026-03-15", "3", "YEAR"), "2029-03-15")
        self.assertIsNone(market._add_time("2026-03-15", "1", "UNLIMITED"))

    def test_with_several_lots_ted_does_not_say_who_won_what(self):
        row = market.ted_result(
            ted(
                **{
                    "result-lot-identifier": ["LOT-0001", "LOT-0002", "LOT-0003"],
                    "winner-name": {"ita": ["BETA SPA", "GAMMA SRL", "BETA SPA"]},
                    "winner-identifier": ["1", "2"],
                    "tender-value": ["1.00", "2.00", "3.00"],
                    "duration-period-value-lot": ["3", "6", "3"],
                }
            )
        )
        self.assertEqual([offer["amount"] for offer in row["winners"]], [None, None])
        self.assertEqual(
            (row["price"], row["estimated"], row["ends"], row["offers"]), (500000, None, None, None)
        )
        self.assertIsNone(market.ted_result(ted(**{"winner-name": None})))

    def test_two_winners_of_one_lot(self):
        two = {"winner-name": {"ita": ["BETA SPA", "GAMMA SRL"]}, "winner-identifier": ["1", "2"]}
        [group] = market.ted_result(ted(**two))["winners"]
        self.assertEqual((group["amount"], len(group["members"])), (450000, 2))
        # The codes can stand in another order than the names.
        self.assertEqual([one["code"] for one in group["members"]], ["", ""])
        row = market.ted_result(ted(**two, **{"tender-value": ["1.00", "2.00"]}))
        self.assertEqual([offer["amount"] for offer in row["winners"]], [None, None])
        self.assertEqual(row["price"], 500000)
        person = market.ted_result(ted(**{**two, "winner-identifier": ["1", "RSSMRA80A41F205X"]}))
        self.assertNotIn("GAMMA", json.dumps(person))

    def test_reading_goes_on_where_it_stopped(self):
        first = list(market.parts(None, 7, TODAY))
        self.assertEqual(first[0], (TODAY - timedelta(days=7), TODAY))
        self.assertEqual(first[-1][0], TODAY - timedelta(days=market.HISTORY_DAYS))
        later = list(market.parts((day(-9), day(-360)), 7, TODAY))
        self.assertEqual([since.isoformat() for since, _ in later], [day(-9), day(-2), day(-365)])


class MarketTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.answers = {"7": [], market.EARLY: [], "ted": []}
        for target in (
            patch("tender_ai.database.connection.DB_PATH", Path(temp.name) / "test.db"),
            patch.object(market, "HISTORY_DAYS", 7),
            patch.object(market.site_rules, "refusal", return_value=""),
            patch.object(market.time, "sleep"),
            patch.object(notices, "_page", self.page),
            patch.object(market, "post_search", self.search),
        ):
            target.start()
            self.addCleanup(target.stop)
        with database(initialize=True):
            pass
        self.client = TestClient(create_app())

    def page(self, _session, since, until, _page, groups):
        wanted = [
            e
            for e in self.answers[groups]
            if since.isoformat() <= e["dataPubblicazione"][:10] <= until.isoformat()
        ]
        return {"content": wanted, "totalPages": 1}

    def search(self, body):
        if self.answers["ted"] is None:
            raise requests.ConnectionError
        reply = requests.Response()
        reply.status_code = 200
        reply._content = json.dumps({"notices": self.answers["ted"]}).encode()
        return reply

    def get(self, path="", **query):
        reply = self.client.get(f"/market{path}", params=query)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def test_summary_of_winners_and_buyers(self):
        group = [("ALFA SRL", "01234567890"), ("DELTA SRL", "00000000022")]
        self.answers["7"] = [
            entry("1", [lot(), lot("B000000002", price=70_000), lot("B000000003", price=60_000)]),
            entry("2", [lot("B000000004", winners=group, price=90_000)], buyer="ASL Esempio"),
            entry(
                "3", [lot("B000000005", cpv="Rivelatori di metallo", winners=[("OMEGA SPA", "00000000033")])]
            ),
        ]
        market.update()
        found = self.get(work="Cleaning")
        self.assertEqual((found["numbers"]["awards"], found["numbers"]["value"]), (4, 300_000))
        self.assertEqual(found["numbers"]["discount"], 25)
        alfa = found["winners"][0]
        # The price of the group is not counted for one of its members.
        self.assertEqual((alfa["wins"], alfa["alone"], alfa["value"], alfa["buyers"]), (4, 3, 210_000, 2))
        self.assertEqual([buyer["name"] for buyer in found["buyers"]], ["Comune di Prova", "ASL Esempio"])
        self.assertTrue(all(award["url"].startswith("https://") for award in found["awards"]))
        self.assertEqual(set(found["covered"]), {"early", "ted", "results"})

        wins = self.get("/awards", winner=alfa["key"])
        self.assertEqual(len(wins["awards"]), 4)
        history = self.get("/awards", buyer="COMUNE DI PROVA")
        self.assertEqual((history["numbers"]["awards"], len(history["years"])), (4, 1))
        self.assertEqual(self.get(region="Lazio")["numbers"]["awards"], 0)
        number = self.client.post(
            "/companies", json={"profile": {**profile(), "cpv_prefixes": ["909"]}}
        ).json()["id"]
        self.assertEqual(self.get(company=number)["numbers"]["awards"], 4)
        for wrong in ({"work": "Nothing"}, {"company": 99}):
            self.assertEqual(self.client.get("/market", params=wrong).status_code, 422)
        self.assertEqual(self.client.get("/market/awards").status_code, 422)

    def test_a_framework_has_no_discount_and_few_prices_no_median(self):
        framework = lot("B000000002", accordo_quadro="Accordo quadro, senza riapertura della gara")
        self.answers["7"] = [entry("1", [lot(), framework, lot("B000000003", price=120_000)])]
        market.update()
        found = self.get()
        by_cig = {award["cig"]: award["discount"] for award in found["awards"]}
        self.assertEqual(by_cig, {"B000000001": 20, "B000000002": None, "B000000003": None})
        self.assertIsNone(found["numbers"]["discount"])

    def test_the_same_award_on_ted_and_anac_is_one(self):
        self.answers["ted"] = [ted("5-2026"), ted("6-2026")]
        self.answers["7"] = [entry("1", [lot()], ted="5-2026")]
        for _ in range(2):  # Reading it again changes nothing.
            market.update()
            awards = self.get()["awards"]
            self.assertEqual(sorted(award["source"] for award in awards), ["anac", "ted"])
        [mine] = [award for award in awards if award["source"] == "anac"]
        self.assertEqual(mine["ends_from"], "calculated")
        ending = self.get("/ending", within=3)
        self.assertEqual(len(ending), 2)
        self.assertEqual(self.get("/ending", within=1), [])

    def test_a_winner_that_ted_only_names_is_the_same_company(self):
        names = {"winner-name": {"ita": ["Alfa s.r.l.", "GAMMA SRL"]}, "winner-identifier": ["2", "1"]}
        self.answers["ted"] = [ted("5-2026", **names)]
        self.answers["7"] = [
            entry("1", [lot(winners=[("ALFA S.R.L.", "01234567890")])]),
            entry("2", [lot("B2", winners=[("Alfa s.r.l.", "01234567890")])]),
        ]
        market.update()
        alfa = self.get()["winners"][0]
        self.assertEqual((alfa["key"], alfa["wins"]), ("01234567890", 3))
        self.assertEqual(len(self.get("/awards", winner=alfa["key"])["awards"]), 3)
        self.assertEqual(len(self.get("/awards", winner="GAMMASRL")["awards"]), 1)

    def test_a_newer_notice_replaces_the_result(self):
        self.answers["7"] = [entry("1.b", [lot(price=1)], -1), entry("1.a", [lot(price=2)], -3)]
        market.update()
        [award] = self.get()["awards"]
        self.assertEqual((award["price"], award["notice"]), (1, "notice-1.b"))

    def test_early_notices(self):
        survey, plan = "INDAGINI_DI_MERCATO_SOTTO_SOGLIA", "AVVISI_DI_PRE-INFORMAZIONE_INFORMATIVI"
        open_until, closed = f"{day(9)}T11:00:00.000+00:00", f"{day(-1)}T11:00:00.000+00:00"
        self.answers[market.EARLY] = [
            entry("1", [lot(winners=())], kind=survey, closing=open_until),
            entry("2", [lot(winners=())], kind=survey, closing=closed),
            entry("3.a", [lot(winners=())], -4, kind=plan),
            entry("3.b", [lot(winners=())], -2, kind=plan),
            entry("4", kind="ELENCHI_OPERATORI_ECONOMICI"),
        ]
        market.update()
        found = self.get("/early")
        self.assertEqual([item["notice"] for item in found], ["notice-1", "notice-3.b"])
        self.assertEqual((found[0]["value"], found[0]["region"]), (100_000, "Lombardia"))
        self.assertTrue(found[0]["url"].endswith("/avvisi/notice-1"))
        self.assertEqual(len(self.get("/early", kind="plan")), 1)

    def test_one_source_that_fails_does_not_stop_the_others(self):
        self.answers["ted"], self.answers["7"] = None, [entry("1", [lot()])]
        with self.assertLogs(market.logger, "WARNING"):
            self.assertEqual(market.update(), {"early": 0, "ted": 0, "results": 1})
        self.assertNotIn("ted", self.get()["covered"])
        with patch.object(market.site_rules, "refusal", return_value="no tools"):
            with self.assertLogs(market.logger, "WARNING"), self.assertRaises(RuntimeError):
                market.update()

    def test_nothing_saved_yet(self):
        found = self.get()
        self.assertEqual((found["covered"], found["numbers"]["awards"], found["awards"]), ({}, 0, []))


if __name__ == "__main__":
    unittest.main()
