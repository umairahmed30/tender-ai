"""Notices of ANAC's register, using the layout that its search returned in December 2026."""

import json
import unittest
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

from tender_ai.anac import notices as anac
from tender_ai.anac.codes import cpv_code, place_code
from tender_ai.api.app import create_app
from tender_ai.collector import batch, by_hand
from tender_ai.database import notice_summary
from tender_ai.database.connection import database
from tender_ai.database.notices import ANAC_FILE, latest_deadlines, official_notice, repeated
from tender_ai.documents.document_text import extract_pages
from tender_ai.extraction.extract import extract
from tender_ai.matching.engine import evaluate_database
from tender_ai.ted import notice_details
from tender_ai.ted.fetch_notices import save_notice

TODAY = date.today()
PAGE = "https://acercampania.tuttogare.it/gare/dettaglio.php?codice=668"


def day(days):
    return (TODAY + timedelta(days=days)).isoformat()


def lot(cig, name, **extra):
    return {
        "tipo_oggetto": "lotto",
        "cig": cig,
        "natura_principale": "Lavori",
        "descrizione": name,
        "cpv": "Lavori di riparazione e ripristino",
        "valore_complessivo_stimato": 601652.4,
        "documenti_di_gara_link": PAGE,
        "luogo_nuts": "Caserta",
        "luogo_istat": "CASERTA",
        "durata_contratto": "48",
        "categorie": [{"codice": "OG 10", "descrizione": "OG 10 - IMPIANTI DI PUBBLICA ILLUMINAZIONE"}],
        **extra,
    }


def entry(number="1", published=0, closing=30, title=None, ted=None, lots=None, text="", **extra):
    """One notice. The deadline is noon in UTC."""
    return {
        "idAvviso": f"notice-{number}-{published}",
        "idAppalto": f"tender-{number}",
        "codiceScheda": "P2_16",
        "dataScadenza": f"{day(closing)}T12:00:00.000+00:00",
        "dataPubblicazione": f"{day(published)}T07:00:00.402+00:00",
        "oscurato": False,
        "templates": [
            {
                "lingua": "it",
                "template": {
                    "metadata": {
                        "titolo": title,
                        "descrizione": text
                        or r"Manutenzione degli impianti \"elettrici\", citt&#224; di Caserta",
                        "link_eform_ted": ted
                        and f"https://ted.europa.eu/udl?uri=TED:NOTICE:{ted}:TEXT:IT:HTML",
                    },
                    "sections": [
                        {
                            "name": "SEZ. A - Committente",
                            "fields": {
                                "soggetti_sa": [
                                    {"denominazione_amministrazione": "AGENZIA CAMPANA PER L'EDILIZIA"}
                                ]
                            },
                        },
                        {"name": "SEZ. B - Dati Generali", "fields": {"documenti_di_gara_link": PAGE}},
                        {
                            "name": "SEZ. C - Oggetto",
                            "items": lots or [lot("BE7A69D232", "Zona 1"), lot("BE7A69E305", "Zona 2")],
                        },
                    ],
                },
            }
        ],
        **extra,
    }


class AnacTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.published, self.asked = [entry()], []
        for target in (
            patch("tender_ai.database.connection.DB_PATH", self.folder / "test.db"),
            patch.object(notice_summary, "DOCS_DIR", self.folder / "docs"),
            patch.object(anac, "ANAC_RAW_DIR", self.folder / "raw"),
            patch.object(anac, "PAGE_SIZE", 2),
            patch.object(anac.site_rules, "refusal", return_value=""),
            patch.object(anac.time, "sleep"),
            patch.object(anac.requests.Session, "get", self.answer),
        ):
            target.start()
            self.addCleanup(target.stop)

    def answer(self, url, params, headers, timeout):
        self.asked.append(params)
        start = params["page"] * params["size"]
        first, last = (
            datetime.strptime(params[f"dataPubblicazione{end}"], "%d/%m/%Y").date().isoformat()
            for end in ("Start", "End")
        )
        published = [item for item in self.published if first <= item["dataPubblicazione"][:10] <= last]
        content = published[start : start + params["size"]]
        reply = requests.Response()
        reply.status_code = 200
        pages = -(-len(published) // params["size"])
        reply._content = json.dumps(
            {"content": deepcopy(content), "totalPages": pages, "totalElements": len(published)}
        ).encode()
        return reply

    def rows(self, columns="tender_id"):
        with database(read_only=True) as db:
            return db.execute(f"SELECT {columns} FROM tenders ORDER BY rowid").fetchall()

    def test_a_notice_is_saved_like_one_from_ted(self):
        self.assertEqual(anac.update(), {"new": ["BE7A69D232"], "moved": [], "complete": True})
        source, title, buyer, cpv, place, links, paths = self.rows(
            "source, title, buyer, cpv_codes, place_of_performance, doc_urls, local_paths"
        )[0]
        self.assertEqual((source, buyer), ("anac", "AGENZIA CAMPANA PER L'EDILIZIA"))
        self.assertEqual(
            title,
            "Italia – Lavori di riparazione e ripristino – "
            'Manutenzione degli impianti "elettrici", città di Caserta',
        )
        self.assertEqual((json.loads(cpv), json.loads(place)), (["45453000"], ["ITF31"]))
        self.assertEqual(json.loads(links)["buyer_pages"], [PAGE])

        path = Path(json.loads(paths)[0])
        self.assertEqual(path.name, ANAC_FILE)
        fields = extract([path], page_reader=extract_pages)["fields"]
        # Noon in UTC is 13:00 or 14:00 in Italy.
        self.assertRegex(fields["deadline"][0]["value"], rf"^{day(30)} 1[34]:00$")
        self.assertEqual(fields["contract_value"][0]["value"], "€ 1.203.304,80")
        self.assertNotIn("Durata", path.read_text())

    def test_the_web_app_shows_the_source_and_the_official_page(self):
        anac.update()
        with database() as db:
            save_notice(db, {"publication-number": "1-2026", "notice-title": "Altro"}, "raw.json", False)
        with TestClient(create_app()) as client:
            for source, expected in (("anac", ["BE7A69D232"]), ("ted", ["1-2026"])):
                items = client.get(f"/tenders?source={source}").json()["items"]
                self.assertEqual([item["tender_id"] for item in items], expected)
            self.assertEqual(client.get("/tenders?source=other").status_code, 422)
            tender = client.get("/tenders/BE7A69D232").json()
        self.assertEqual(tender["notice_url"], "https://pubblicitalegale.anticorruzione.it/bandi/notice-1-0")
        self.assertEqual(
            tender["requirements"], ["Categoria di lavori: OG 10 - IMPIANTI DI PUBBLICA ILLUMINAZIONE"]
        )
        self.assertIsNotNone(tender["added_at"])
        self.assertEqual(tender["missing"], "not_visited")

    def test_only_open_tenders_that_ted_does_not_have_are_added(self):
        same = "Servizio di pulizia degli uffici comunali di via Roma"
        with database(initialize=True) as db:
            notice_details.create_table(db)
            from_ted = {
                "publication-number": "7-2026",
                "notice-title": {"ita": f"Italia – Servizi di pulizia – {same.upper()}"},
                "buyer-name": {"ita": ["Agenzia Campana per l'Edilizia Residenziale"]},
                "deadline-receipt-tender-date-lot": [day(30)],
            }
            save_notice(db, from_ted, "raw.json", False)
            db.execute(
                "INSERT INTO notice_details VALUES ('7-2026', 'p', ?, '[]', '')", (json.dumps(from_ted),)
            )
        self.published = [
            entry("on-ted", ted="8-2026"),
            entry("closed", closing=-1),
            entry("no-date", dataScadenza=None),
            entry("hidden", oscurato=True),
            entry("saved-before", text=same),
            entry("new", lots=[lot("BE00000001", "x")]),
        ]
        self.assertEqual(anac.update()["new"], ["BE00000001"])
        self.assertEqual([params["page"] for params in self.asked][:3], [0, 1, 2])

    def test_a_correction_moves_the_deadline(self):
        self.published = [entry(published=-3)]
        anac.update()
        # The newest notice comes first, and its first lot can be another one.
        changed = entry(published=-1, closing=45, lots=[lot("BE7A69E305", "Zona 2")])
        self.published = [changed, entry(published=-3)]
        self.assertEqual(anac.update(), {"new": [], "moved": ["BE7A69D232"], "complete": True})
        with database(read_only=True) as db:
            self.assertEqual(latest_deadlines(db), {"BE7A69D232": [day(45)]})
        with TestClient(create_app()) as client:
            tender = client.get("/tenders/BE7A69D232").json()
        self.assertEqual([step["published"] for step in tender["history"]], [day(-3), day(-1)])
        # Reading the same days again changes nothing.
        self.assertEqual(anac.update(), {"new": [], "moved": [], "complete": True})
        with TestClient(create_app()) as client:
            self.assertEqual(client.get("/tenders/BE7A69D232").json()["history"], tender["history"])
        self.assertEqual(self.asked[1]["dataPubblicazioneStart"], f"{TODAY - timedelta(days=90):%d/%m/%Y}")
        self.assertEqual(self.asked[-1]["dataPubblicazioneStart"], f"{TODAY - timedelta(days=7):%d/%m/%Y}")

    def test_a_ted_notice_that_comes_later_is_not_shown_twice(self):
        anac.update()
        with database() as db:
            save_notice(db, {"publication-number": "9-2026", "notice-title": "Altro"}, "raw.json", False)
            db.execute(
                "INSERT INTO notice_details VALUES ('9-2026', 'p', ?, '[]', '')",
                (json.dumps({"publication-number": "9-2026", "notice-title": "Altro"}),),
            )
            self.assertEqual(repeated(db), set())
        self.published = [entry(ted="9-2026")]
        anac.update()
        with database(read_only=True) as db:
            self.assertEqual(repeated(db), {"9-2026"})

    def test_tenders_from_ted_get_their_codes_too(self):
        with database(initialize=True) as db:
            notice_details.create_table(db)
            for number, newest in (("7-2026", "9-2026"), ("8-2026", "8-2026")):
                save_notice(db, {"publication-number": number, "notice-title": "x"}, "raw.json", False)
                steps = json.dumps([{"deadline": day(9), "notice": number, "published": day(-9)}])
                db.execute(
                    "INSERT INTO notice_details VALUES (?, 'p', ?, ?, '')",
                    (number, json.dumps({"publication-number": newest}), steps),
                )
        self.published = [entry("1", ted="9-2026"), entry("2", ted="5-2026", lots=[lot("BE00000009", "x")])]
        self.assertEqual(anac.update()["new"], [])
        self.assertEqual(official_notice("7-2026")["cig"], ["BE7A69D232", "BE7A69E305"])
        self.assertEqual(official_notice("8-2026")["cig"], [])
        with TestClient(create_app()) as client:
            found = client.get("/tenders?q=be7a69e305").json()["items"]
            self.assertEqual([item["tender_id"] for item in found], ["7-2026"])
            self.assertEqual(client.get("/tenders/7-2026").json()["cig"], ["BE7A69D232", "BE7A69E305"])

    def test_ted_is_not_asked_about_tenders_from_anac(self):
        anac.update()
        with database() as db, patch("requests.post") as ted:
            self.assertEqual(notice_details.update(db)["missing"], [])
            ted.assert_not_called()

    def test_documents_come_from_the_link_in_the_notice(self):
        anac.update()
        file = self.folder / "docs" / "BE7A69D232" / "buyer-1.pdf"
        for found, status in (([file], "buyer_docs_only"), ([], "review_required")):
            with (
                self.subTest(found=found),
                patch.object(batch, "DOCS_DIR", self.folder / "docs"),
                patch.object(batch, "DATA_DIR", self.folder),
                patch.object(batch, "is_buyer_page", return_value=False),
                patch.object(batch, "discover", return_value=found) as visit,
                patch.object(batch, "try_download_pdf") as ted_pdf,
            ):
                result = batch.run_batch(1, tender_id="BE7A69D232")[0]
                self.assertEqual((visit.call_args.args[0], result["status"]), (PAGE, status))
                # The notice helps to recognise the tender when the link is only a start page.
                self.assertEqual(visit.call_args.args[4]["publication-number"], "BE7A69D232")
                ted_pdf.assert_not_called()

    def test_removing_the_last_own_file_brings_the_summary_back(self):
        anac.update()
        own = self.folder / "own.txt"
        own.write_text("Disciplinare di gara")
        with patch.object(by_hand, "DOCS_DIR", self.folder / "docs"):
            saved = by_hand.import_documents("BE7A69D232", [own])
            self.assertNotIn(ANAC_FILE, self.rows("local_paths")[0][0])
            self.assertTrue(by_hand.remove_document("BE7A69D232", Path(saved[0]).name))
        self.assertIn(ANAC_FILE, self.rows("local_paths")[0][0])

    def test_companies_are_matched_by_code_and_region(self):
        anac.update()
        profile = json.loads((Path(__file__).parents[2] / "examples" / "company.json").read_text())
        profile |= {"cpv_prefixes": ["45453"], "regions": ["Campania"]}
        with database(initialize=True) as db:
            result = evaluate_database(db, profile)[0]
        signals = {signal["name"]: signal["status"] for signal in result["signals"]}
        self.assertEqual((signals["cpv"], signals["region"], signals["deadline"]), ("pass",) * 3)

    def test_a_failure_keeps_the_finished_parts_and_the_next_run_goes_on(self):
        newest = entry("changed", published=-3, closing=20, lots=[lot("BE00000002", "x")])
        self.published = [
            entry("old", published=-80, lots=[lot("BE00000001", "x")]),
            entry("later", published=-10, lots=[lot("BE00000003", "x")]),
            entry("changed", published=-20, closing=9, lots=[lot("BE00000002", "x")]),
            newest,
        ]
        good, broken_day = self.answer, TODAY - timedelta(days=30)

        def broken(session, url, params, **options):
            first, last = (
                datetime.strptime(params[f"dataPubblicazione{end}"], "%d/%m/%Y").date()
                for end in ("Start", "End")
            )
            if first <= broken_day <= last:
                raise requests.ReadTimeout
            return good(url, params, **options)

        with patch.object(anac.requests.Session, "get", broken), self.assertLogs(anac.logger, "WARNING"):
            result = anac.update()
        # The newest days come first, then the oldest ones.
        self.assertEqual(result, {"new": ["BE00000002", "BE00000001"], "moved": [], "complete": False})

        self.asked.clear()
        self.published.remove(newest)
        seen = []
        result = anac.update(lambda done, total: seen.append((done, total)))
        self.assertEqual(result, {"new": ["BE00000003"], "moved": [], "complete": True})
        self.assertEqual(*seen[-1])
        starts = {params["dataPubblicazioneStart"] for params in self.asked}
        self.assertNotIn(f"{TODAY - timedelta(days=90):%d/%m/%Y}", starts)
        # The older notice of a tender does not bring its old deadline back.
        with database(read_only=True) as db:
            self.assertEqual(latest_deadlines(db)["BE00000002"], [day(20)])
        # Now only the last days are read again.
        self.asked.clear()
        anac.update()
        self.assertEqual(self.asked[0]["dataPubblicazioneStart"], f"{TODAY - timedelta(days=7):%d/%m/%Y}")

    def test_older_weeks_wait_when_the_time_is_over(self):
        self.published = [entry("old", published=-80, lots=[lot("BE00000001", "x")]), entry("new")]
        with patch.object(anac.time, "monotonic", side_effect=[0, *[100] * 50]):
            self.assertEqual(anac.update(limit=10), {"new": ["BE7A69D232"], "moved": [], "complete": True})
        self.assertEqual(anac.update()["new"], ["BE00000001"])

    def test_no_day_is_left_out_between_two_parts(self):
        for days in (0, 1, 7, 8, 90):
            with self.subTest(days=days):
                found = list(anac.parts(TODAY - timedelta(days=days), TODAY))
                self.assertEqual((found[0][0], found[-1][1]), (TODAY - timedelta(days=days), TODAY))
                self.assertTrue(all(one[1] == two[0] for one, two in zip(found, found[1:], strict=False)))

    def test_half_a_part_is_never_saved_and_a_refusal_is_followed(self):
        self.published = [entry(str(number)) for number in range(4)]
        good = self.answer

        def broken(session, url, params, **options):
            if params["page"] == 1:
                raise requests.ConnectionError
            return good(url, params, **options)

        with (
            patch.object(anac.requests.Session, "get", broken),
            self.assertLogs(anac.logger, "WARNING"),
            self.assertRaises(requests.ConnectionError),
        ):
            anac.update()
        self.assertEqual(self.rows(), [])
        # Without any answer the step has failed.
        with (
            patch.object(anac.requests.Session, "get", side_effect=requests.ConnectionError),
            self.assertLogs(anac.logger, "WARNING"),
            self.assertRaises(requests.ConnectionError),
        ):
            anac.update()
        self.asked.clear()
        with patch.object(anac.site_rules, "refusal", return_value="no tools"):
            self.assertRaises(anac.Refused, anac.update)
        self.assertEqual(self.asked, [])


class ConvertTests(unittest.TestCase):
    def test_links_typed_by_buyers_are_repaired(self):
        for written, expected in (
            ("https:\\\\www.comune.milano.it", "https://www.comune.milano.it"),
            ("http://www.comune.varazze.sv.it/ ", "http://www.comune.varazze.sv.it/"),
            ("www.asmecomm.it/gara", "https://www.asmecomm.it/gara"),
            (
                "https://at.example.it/\nTrasparente/\nFamily.aspx",
                "https://at.example.it/Trasparente/Family.aspx",
            ),
            ("https://example.it/codice/GL 6 2026", "https://example.it/codice/GL%206%202026"),
            ("https://fondazionemilano/id/1370", ""),
            ("vedi disciplinare", ""),
            (None, ""),
        ):
            with self.subTest(written=written):
                self.assertEqual(anac.link(written), expected)

    def test_words_become_codes(self):
        self.assertEqual(cpv_code("Servizi  di pulizia di edifici"), "90911200")
        self.assertEqual(cpv_code("Something else"), "")
        self.assertEqual(place_code("Reggio Calabria"), "ITF65")
        # Towns stand for their region. ANAC writes them in capitals.
        self.assertEqual(place_code("SESTU"), "ITG2")
        self.assertEqual(place_code("SAVONA"), "ITC32")
        self.assertEqual(place_code("CASTRO"), "", "There are two towns with this name")
        self.assertEqual(place_code(None), "")

    def test_a_tender_without_cig_gets_an_own_id(self):
        converted = anac.convert(entry(lots=[lot("", "x", cpv="Unknown words", categorie=None)]))
        self.assertEqual(converted["publication-number"], "ANAC-tender-1")
        self.assertEqual(converted["classification-cpv"], [])


if __name__ == "__main__":
    unittest.main()
