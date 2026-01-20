"""Collect documents from buyer portals, with small copies of their real answers."""

import hashlib
import json
import unittest
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests

from tender_ai.collector import crawler, site_rules
from tender_ai.collector.outcomes import problem
from tender_ai.collector.portals import aflink, sintel
from tender_ai.collector.start_pages import EMPULIA
from tests.integration.test_collection import PDF, response

HEADERS = {"User-Agent": "TenderResearchBot/0.1"}
CHECKSUM = hashlib.sha256(PDF).hexdigest().upper()
NOTICE = {
    "notice-title": {
        "ita": "Italia – Servizi cimiteriali – Servizi cimiteriali e custodia del Comune di Carosino"
    },
    "buyer-name": {"ita": ["Unione dei Comuni Montedoro"]},
    "deadline-receipt-tender-date-lot": ["2027-01-20+01:00"],
}


def label(host, name, slash="/"):
    """One attachment button, as AFLink portals write it."""
    value = f"{name}*pdf*21*ab12_2026*SHA256*{CHECKSUM}*2026-12-18T12:00:40".replace("'", "\\'")
    script = (
        f"\n   window.open(\n 'https://{host}{slash}/application/CTL_Library/functions/field/DisplayAttach.ASP"
        f"?OPERATION=DISPLAY&FIELD=Allegato&PATH=%2E%2E%2F&TECHVALUE=' +\n   escape('{value}') +\n"
        "  '&FORMAT=I%2CN',\n  )"
    )
    return f'<label class="Attach_label" onclick="{escape(script)}">{name}</label>'


class PortalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.notes, self.opened, self.pages = [], [], {}
        site_rules._RULES.clear()
        self.addCleanup(site_rules._RULES.clear)
        self.addCleanup(crawler._PACE.clear)

    def visit(self, url, notice=None):
        """Answer each address from self.pages. Every other address does not exist."""

        def get(_session, address, _headers):
            self.opened.append(address)
            found = next((page for start, page in self.pages.items() if address.startswith(start)), None)
            if found is None or isinstance(found, int):
                answer = response(address, b"", "text/html", found or 404)
                answer.raise_for_status()
            body, mime = (found, "application/pdf") if found == PDF else (found, "text/html")
            if isinstance(found, dict):
                body, mime = json.dumps(found).encode(), "application/json; charset=utf-8"
            return response(address, body.encode() if isinstance(body, str) else body, mime)

        with patch.object(crawler, "public_get", side_effect=get):
            return list(crawler.discover(url, self.folder, HEADERS, self.notes.append, notice))

    def names(self):
        manifest = json.loads(next(self.folder.glob("attachments-*.json")).read_text())
        return {item["name"]: item["status"] for item in manifest["attachments"]}

    def test_aflink_portal_with_a_data_feed(self):
        host = "place-vda.aflink.it"
        page = "<soap><table>" + label(host, "Patto di integrita' (1).pdf") + label(host, "Disciplinare.pdf")
        page += '<label class="Attach_label" onclick="' + escape(
            "window.open('https://x/DisplayAttach.ASP?TECHVALUE=' + escape('') + '&FORMAT=I%2CN');"
        )
        page += '"></label></table></soap>'
        self.pages = {
            f"https://{host}/rest/api/v1/Rss/GetRssDetailById?idDoc=14": {
                "status": True,
                "response": {"typeDoc": "BANDO_GARA_PORTALE", "mlXslt": "XSLT_BANDO_GARA_PORTALE"},
            },
            f"https://{host}/rest/api/v1/Rss/GetRssDetail?": {"status": True, "response": escape(page)},
            f"https://{host}//application/CTL_Library/": PDF,
        }
        saved = self.visit(f"https://{host}//Application/CustomDoc/DettaglioProcedura.asp?ID=14")
        self.assertEqual([path.read_bytes() for path in saved], [PDF, PDF])
        self.assertEqual(self.names(), {"Patto di integrita' (1).pdf": "saved", "Disciplinare.pdf": "saved"})
        feed = next(url for url in self.opened if "GetRssDetail?" in url)
        self.assertEqual(parse_qs(urlsplit(feed).query)["ml_xslt"], ["XSLT_BANDO_GARA_PORTALE"])

    def test_older_aflink_portal_answers_with_a_page(self):
        host = "giada.areacom.eu"
        address = f"https://{host}/Application/CustomDoc/DettaglioProcedura.asp?ID=37"
        # Its data feed answers with an error, so the page itself is read.
        self.pages = {
            f"https://{host}/rest/": 500,
            address: "<html>" + label(host, "Capitolato Tecnico.pdf", slash=""),
            f"https://{host}/application/CTL_Library/": PDF,
        }
        self.assertEqual(len(self.visit(address)), 1)
        self.assertIsNone(aflink.tender_key("https://example.it/tender/37"))

    def test_plain_links_to_the_portal_s_file_server(self):
        value = f"A%20-Disciplinare%20rev.07.pdf*pdf*21*r7_2026*SHA256*{CHECKSUM}*2026-12-22T16:22:14"
        file = f"https://siaps.soresa.it/application/CTL_Library/functions/field/DisplayAttach.ASP?FIELD=A&TECHVALUE={value}"
        page = "https://portale.soresa.it/aflink/direct/link/?id=48"
        self.pages = {
            page: f'<html><a href="{escape(file)}">Disciplinare</a>',
            "https://siaps.soresa.it/app": PDF,
        }
        self.assertEqual(len(self.visit(page)), 1)
        self.assertEqual(self.names(), {"A -Disciplinare rev.07.pdf": "saved"})

    def test_tender_is_found_on_a_later_page_of_the_list(self):
        def card(number, title, day):
            return (
                f"<article><span>SCADENZA: {day} 12:00</span><h2><a href='/announcements/{number}'>{title}</a></h2>"
                f'<a href="/announcements/{number}">LEGGI</a> Indetta da: Comune di Carosino</article>'
            )

        site = "https://montedoro.traspare.com"
        row = '<tr class="searchable_docatt_all_tr"><td>{}</td><td>{}</td><td>18/12/2026</td><td><a href="{}"></a>'
        self.pages = {
            f"{site}/announcements?status=2": "<html>"
            + card(1, "Lavori stradali", "20/01/2027")
            + '<a href="/announcements?page=2&amp;status=2">2</a>',
            f"{site}/announcements?page=2": "<html>"
            + card(
                32195,
                "Procedura aperta: custodia e servizi cimiteriali, Comune di Carosino (TA)",
                "20/01/2027",
            ),
            f"{site}/announcements/32195": "<html><table>"
            + row.format("Disciplinare", "gara.pdf", "/fs_public_action?do=download_document&amp;id=1")
            + row.format(
                "Bando di gara",
                "Bando rev01.pdf",
                "/fs_public_action?do=download_document_attachment&amp;id=2",
            )
            + "</table>",
            f"{site}/fs_public_action": PDF,
            f"{site}/": "<html>Start page",
        }
        self.assertEqual(len(self.visit(f"{site}/", NOTICE)), 2)
        self.assertEqual(self.names(), {"gara.pdf": "saved", "Bando rev01.pdf": "saved"})

    def test_acquistitelematici_under_the_buyer_s_own_address(self):
        site = "https://acquisti.retiambiente.it"
        entry = {
            "title": "Servizi cimiteriali e custodia - Carosino",
            "url_tender": "/tender/9",
            "expiring_date": "2027-01-20 12:00:00",
        }
        self.pages = {
            f"{site}/ws/tender/fe": {"data": [entry]},
            f"{site}/tender/9": '<html><a href="/tender-docs/9">Documentazione di gara</a>',
            f"{site}/tender-docs/9": {"html": '<a href="/tender/documenti/1">Disciplinare di gara</a>'},
            f"{site}/tender/documenti/1": PDF,
            f"{site}/": '<html><a href="/list/tender/procedure-gara">Gare</a>',
        }
        self.assertEqual(len(self.visit(f"{site}/", NOTICE)), 1)
        # A link to the buyer's own editing screen opens the public page.
        for ending in ("", "/dms/documents"):
            self.assertEqual(len(self.visit(f"{site}/admin123/tender/9{ending}", NOTICE)), 1)

    def test_sintel_compares_title_buyer_and_deadline(self):
        def row(number, title, buyer, day):
            return (
                f"<tr><td>{number}</td><td>{buyer}</td>"
                f'<td><a href="auctionDetail.xhtml?id={number}">{title}</a></td><td>{day} 12:00</td></tr>'
            )

        search = (
            '<form name="f"><input name="f:auctionName" value=""/><input name="f:auctionStatus" type="checkbox"'
            ' value="Open" checked/><input name="javax.faces.ViewState" value="1"/></form>'
        )
        posted = []

        def post(_self, url, data, **_options):
            posted.append(data)
            rows = row(
                7,
                "GARA PER SERVIZI CIMITERIALI E CUSTODIA - CAROSINO",
                "UNIONE COMUNI MONTEDORO",
                "20/01/2027",
            )
            return response(url, (search + rows).encode(), "text/html")

        with (
            patch.object(requests.Session, "post", post),
            requests.Session() as session,
        ):
            found = sintel.search(
                session, NOTICE, HEADERS, lambda _s, url, _h: response(url, search.encode(), "text/html")
            )
        self.assertEqual(found, sintel.DETAIL + "?id=7")
        self.assertEqual(
            posted,
            [[("f:auctionName", "CIMITERIALI"), ("javax.faces.ViewState", "1"), ("f:auctionStatus", "Open")]],
        )
        for address in ("https://www.ariaspa.it/wps/portal/Aria", sintel.SEARCH, f"https://{sintel.HOST}"):
            self.assertTrue(sintel.is_directory(address))
        self.assertFalse(sintel.is_directory(found))

    def test_the_code_finds_a_tender_whose_title_and_deadline_changed(self):
        notice = NOTICE | {"cig": ["BE00000001", "BE6338A9D5"]}
        traspare = "https://cuc.traspare.com"
        feed = "https://buyer.acquistitelematici.it"
        detail = EMPULIA + "New_Dettaglio%20Bando.aspx?bando=3&amp;tipo=x"
        cells = ["", "Rettifica", "Un altro ente", "1,00", "30/12/2026 12:00", "BE6338A9D5", ""]
        self.pages = {
            f"{traspare}/announcements?status=2": "<html><article><h2>Accordo quadro SAD</h2> SCADENZA: 21/01/2027 "
            'CIG: BE6338A9D5 <a href="/announcements/4160">LEGGI</a></article>',
            f"{traspare}/announcements/4160": '<html><a href="/a/disciplinare.pdf">Disciplinare</a>',
            f"{traspare}/a/disciplinare.pdf": PDF,
            f"{traspare}": "<html>Start page",
            f"{feed}/ws/tender/fe?query%5B%24or%5D%5B0%5D%5Bcig_number%5D%5B%24like%5D=BE6338A9D5": {
                "data": [{"url_tender": "/tender/9", "cig_number": "BE6338A9D5", "title": "Altro"}]
            },
            f"{feed}/ws/tender/fe": {"data": []},
            f"{feed}/tender/9": '<html><a href="/a/disciplinare.pdf">Disciplinare</a>',
            f"{feed}/a/disciplinare.pdf": PDF,
            f"{feed}/list/tender/": "<html>List",
            EMPULIA + "Bandi%20di%20gara%20new.aspx": "<html><table><tr>"
            + "".join(f"<td>{cell}</td>" for cell in cells)
            + f'<td><a href="{detail}">Vedi</a></td></tr></table>',
            EMPULIA + "New_Dettaglio": '<html><a href="/a/disciplinare.pdf">Disciplinare</a>',
            "http://www.empulia.it/a/disciplinare.pdf": PDF,
        }
        for start in (
            traspare,
            f"{feed}/list/tender/procedure-gara",
            "http://www.empulia.it/tno-a/empulia/SitePages/Home.aspx",
        ):
            with self.subTest(start=start):
                self.assertEqual(self.visit(start, NOTICE), [])
                self.assertEqual(len(self.visit(start, notice)), 1)
        # The filter of EmPULIA wants percent signs that are encoded twice.
        self.assertTrue(any("CIG%20like%20%27%2525BE6338A9D5%2525%27" in url for url in self.opened))

    def test_sintel_is_searched_by_code_and_aria_is_never_opened(self):
        search = (
            '<form name="f"><input name="f:cigCodeArca" value=""/><input name="f:auctionName" value=""/>'
            '<input name="javax.faces.ViewState" value="1"/></form>'
        )
        row = '<tr><td>7</td><td>COMUNE</td><td><a href="auctionDetail.xhtml?id=7">ALTRO</a></td><td>x</td></tr>'
        button = "<a onclick=\"f({'d:1':'d:1'})\">doc firmati.zip</a>"
        self.pages = {
            sintel.SEARCH: "<html>" + search,
            sintel.DETAIL: f'<html><b>CODICE CIG:</b>BE219804CF<form name="d">{button}</form>',
        }
        posted = []

        def post(_session, url, data, **_options):
            posted.append(dict(data))
            return response(url, (search + row).encode(), "text/html")

        with patch.object(requests.Session, "post", post):
            self.visit("https://www.ariaspa.it/wps/portal/Aria/", NOTICE | {"cig": ["BE219804CF"]})
        self.assertEqual((posted[0]["f:cigCodeArca"], posted[0]["f:auctionName"]), ("BE219804CF", ""))
        self.assertIn(f"Matched Sintel tender: {sintel.DETAIL}?id=7", self.notes)
        # A ZIP on the page of the tender is opened, whatever its name.
        self.assertEqual(posted[-1]["d:1"], "d:1")
        self.assertFalse([url for url in self.opened if "ariaspa" in url])
        self.assertTrue(sintel.is_directory("http://sintel.regione.lombardia.it"))
        self.assertEqual(crawler.provider("www.ariaspa.it"), crawler.provider(sintel.HOST))

    def test_a_very_slow_site_does_not_hold_up_the_update(self):
        self.pages = {"https://buyer.example/": '<html><a href="/disciplinare.pdf">Disciplinare</a>'}
        with patch.object(crawler, "TIME_LIMIT", -1):
            self.assertEqual(self.visit("https://buyer.example/gare/1"), [])
        self.assertIn("time limit reached", self.notes[0])

    def test_rules_of_the_site_are_followed(self):
        page = "https://buyer.example/gare/1"
        cases = (
            (
                b"User-agent: *\nDisallow: /\n\nUser-agent: googlebot\nAllow: /\n",
                "asks automated tools not to",
                "rules",
            ),
            # The server is only broken now, so a later visit can help.
            (503, "cannot show its rules", "no_answer"),
        )
        for rules, reason, kind in cases:
            with self.subTest(reason=reason):
                site_rules._RULES.clear()
                self.opened.clear()
                self.notes.clear()
                self.pages = {"https://buyer.example/robots.txt": rules, page: "<html>"}
                self.assertEqual(self.visit(page), [])
                self.assertEqual(self.opened, ["https://buyer.example/robots.txt"])
                self.assertIn(reason, self.notes[0])
                self.assertEqual(problem({"details": self.notes}), kind)

    def test_site_can_ask_for_slow_visits(self):
        rules = b"User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nDisallow: /private\nCrawl-delay: 5\n"
        self.pages = {
            "https://buyer.tuttogare.it/robots.txt": rules,
            "https://buyer.tuttogare.it/gare": '<html><a href="/private/disciplinare.pdf">Disciplinare</a>',
        }
        self.assertEqual(self.visit("https://buyer.tuttogare.it/gare/dettaglio.php?codice=1"), [])
        self.assertEqual(crawler._PACE, {"tuttogare.it": 5})
        self.assertNotIn("https://buyer.tuttogare.it/private/disciplinare.pdf", self.opened)

    def test_silent_site_is_not_asked_again_and_again(self):
        address = [(0, 0, 0, "", ("93.184.216.34", 443))]
        with (
            patch.object(crawler, "_SILENT", {}),
            patch.object(crawler.socket, "getaddrinfo", return_value=address),
            patch.object(requests.Session, "get", side_effect=requests.ConnectTimeout()) as get,
        ):
            for _ in range(4):
                with self.assertRaises(crawler.Unreachable) as caught:
                    with crawler.public_get(requests.Session(), "https://start.toscana.example/", {}):
                        pass
        self.assertEqual(get.call_count, 2)
        for note in (
            str(caught.exception),
            "x: 429 Client Error: Too Many",
            "Temporary failure in name resolution",
        ):
            self.assertEqual(problem({"details": [f"Needs review: {note}"]}), "no_answer")


if __name__ == "__main__":
    unittest.main()
