"""Extension and suspension notices, using the wording of real buyer notices."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.document_processing.document_text import Page
from tender_ai.extraction.extensions import describe
from tender_ai.extraction.extract import extract
from tender_ai.reports.checklist import render_checklist

INSTRUCTIONS = "Termine per la presentazione delle offerte: 06/11/2026 ore 12.00"


def read(**files):
    texts = {f"{name}.pdf": text if isinstance(text, list) else [text] for name, text in files.items()}
    return extract(
        [Path(name) for name in texts],
        page_reader=lambda path: [Page(i, text, "text") for i, text in enumerate(texts[path.name], 1)],
    )


class ExtensionTests(unittest.TestCase):
    def test_chain_of_notices(self):
        report = read(
            last="""AVVISO DI PROROGA DEI TERMINI
considerato che il termine di presentazione delle offerte fissato al 28/12/2026 coincide con le festività;
nuovo termine per la presentazione delle offerte: giorno 22/01/2027, ore 13:00;
differimento del termine per la proposizione delle richieste di chiarimento: giorno 12/01/2027, ore 13:00;
Roma, 22/12/2026""",
            table="""AVVISO DI PROROGA TERMINI
Adempimento Termine Originario Nuovo Termine Prorogato
Scadenza richiesta chiarimenti (quesiti) 27/10/2026 ore 13.00 16/11/2026 ore 13.00
Termine ultimo presentazione offerte 06/11/2026 ore 12.00 28/12/2026 ore 12.00
Apertura offerte (Prima seduta pubblica) 09/11/2026 ore 09.30 30/12/2026 ore 10.00""",
            disciplinare=INSTRUCTIONS,
        )
        changes = report["deadline_changes"]
        self.assertEqual(changes["status"], "extended")
        self.assertEqual(changes["current"], "2027-01-22 13:00")
        self.assertEqual([c["value"] for c in changes["changes"]], ["2026-12-28 12:00", "2027-01-22 13:00"])
        self.assertEqual(changes["changes"][0]["previous"], "2026-11-06 12:00")
        self.assertEqual(changes["changes"][1]["issued"], "2026-12-22")
        self.assertIn("2027-01-22 13:00", report["warnings"][0])
        self.assertEqual(report["verification"]["deadline"]["status"], "review")
        self.assertIn("[last.pdf, p. 1]", render_checklist(report, Path("checklist.md")))

    def test_wording_variants(self):
        for text, expected in (
            (
                "AVVISO DI POSTICIPO DEL TERMINE\nil termine per la presentazione delle offerte previsto "
                "dalla documentazione di gara è posticipato alle ore 12:00 del giorno 15 dicembre 2026.",
                "2026-12-15 12:00",
            ),
            (
                "Si procederà alla proroga della data presentazione delle offerte:\n"
                "• 11/01/2027 termine ultimo per presentazione offerte\n• 12/01/2027 prima seduta pubblica",
                "2027-01-11",
            ),
            (
                "AVVISO DI RETTIFICA E NUOVI TERMINI\n- TERMINE RISPOSTA AI QUESITI: 08/01/2027\n"
                "- TERMINE PRESENTAZIONI OFFERTE: 14/01/2027",
                "2027-01-14",
            ),
        ):
            with self.subTest(expected=expected):
                changes = read(notice=text)["deadline_changes"]
                self.assertEqual(changes["current"], expected)
                self.assertIsNone(changes["changes"][0]["previous"])

    def test_suspension_until_a_newer_deadline(self):
        pause = "AVVISO DI SOSPENSIONE DELLA PROCEDURA\nLa procedura è sospesa.\nFirmato il 06/11/2026 12:25"
        report = read(disciplinare=INSTRUCTIONS, pause=pause)
        self.assertEqual(report["deadline_changes"]["status"], "suspended")
        self.assertIn("suspended", describe(report["deadline_changes"]))
        resumed = (
            "AVVISO E NUOVI TERMINI\nTERMINE PRESENTAZIONE OFFERTE: 14/01/2027\nFirmato il 10/12/2026 09:43"
        )
        changes = read(disciplinare=INSTRUCTIONS, pause=pause, resumed=resumed)["deadline_changes"]
        self.assertEqual((changes["status"], changes["current"]), ("extended", "2027-01-14"))
        undated = pause.split("\nFirmato")[0]
        changes = read(disciplinare=INSTRUCTIONS, pause=undated, resumed=resumed)["deadline_changes"]
        self.assertEqual(changes["status"], "review")

    def test_other_dates_are_not_extensions(self):
        for text in (
            # Site visits, not offers.
            "Proroga dei termini. Il termine di presentazione delle offerte verrà esteso. "
            "Si intende prorogato fino al 7/12/2026 il termine per i sopralluoghi.",
            # The date a notice was published.
            "A seguito della proroga del termine per la presentazione delle offerte già disposta "
            "con avviso pubblicato in data 18.12.2026, la seduta è rinviata.",
            # Nothing moved.
            "Non è concessa la proroga dei termini. Resta confermato il termine di presentazione "
            "delle offerte: 06/11/2026 ore 12.00",
        ):
            with self.subTest(text=text[:40]):
                self.assertEqual(
                    read(disciplinare=INSTRUCTIONS, notice=text)["deadline_changes"]["changes"], []
                )

    def test_full_instructions_are_not_a_notice(self):
        pages = ["Proroga dei termini in caso di malfunzionamento", INSTRUCTIONS, "", "", ""]
        report = read(disciplinare=pages)
        self.assertEqual(report["deadline_changes"]["status"], "none")
        self.assertEqual(report["fields"]["deadline"][0]["value"], "2026-11-06 12:00")
