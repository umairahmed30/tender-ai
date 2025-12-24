import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from tender_ai.extraction.extract import extract
from tender_ai.extraction.setup_ai import FILES, FOLDER
from tender_ai.reports.check_extraction import compare

DEMO = ROOT / "examples/ai_demo.txt"


class FallbackTests(unittest.TestCase):
    def test_missing_model_preserves_rules(self):
        with patch("tender_ai.extraction.semantic.encoder", side_effect=FileNotFoundError):
            result = extract([DEMO], ai=True)
        self.assertEqual(result["ai"]["status"], "unavailable")
        self.assertEqual(result["fields"]["cpv"][0]["value"], "79620000-6")
        self.assertFalse(result["fields"]["deadline"])

    def test_conflict_is_not_a_match(self):
        self.assertEqual(compare(["2027-01-11 12:00", "2027-12-11"], {"2027-01-11"}), "review")


@unittest.skipUnless(all((FOLDER / Path(n).name).exists() for n in FILES), "Run setup_ai.py")
class SemanticTests(unittest.TestCase):
    def sample(self, text, dates=()):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.txt"
            path.write_text(text)
            return extract([path], dates, ai=True)

    def test_english_source_evidence(self):
        self.assertFalse(extract([DEMO])["fields"]["deadline"])
        result = extract([DEMO], ai=True)
        self.assertEqual(result["ai"]["status"], "active")
        self.assertEqual(result["ai"]["suggestions"], 4)
        self.assertEqual(result["fields"]["deadline"][0]["value"], "2027-03-19 14:30")
        self.assertEqual(result["fields"]["contract_value"][0]["value"], "€450,000")
        for key in ("eligibility", "penalties", "deadline", "contract_value"):
            row = result["fields"][key][0]
            self.assertTrue(row["review"])
            self.assertEqual(row["page"], 1)
            self.assertIn(row["evidence"], DEMO.read_text())

    def test_italian(self):
        result = self.sample("""Le proposte devono giungere entro 12 marzo 2027.
Il budget disponibile per l'intero appalto ammonta a € 150.000.
Sono ammessi soltanto i concorrenti con esperienza nel settore.
Per ogni giorno di ritardo si applica una trattenuta del 2%.""")
        self.assertEqual(result["fields"]["deadline"][0]["value"], "2027-03-12")
        self.assertEqual(result["fields"]["contract_value"][0]["value"], "€ 150.000")
        self.assertTrue(result["fields"]["penalties"])
        self.assertTrue(result["fields"]["eligibility"])

    def test_exclusions(self):
        result = self.sample("""Domanda di partecipazione ai sensi del D.L. 10 febbraio 2009.
Questions about proposals must reach us by 19 March 2027.
Sanzione amministrativa pecuniaria da 500 a 3.000 euro.
The bid security deposit is €100.
Applicants must submit proposals by 31 February 2027.""")
        self.assertEqual(result["ai"]["status"], "active")
        for key in ("deadline", "contract_value", "penalties"):
            self.assertFalse(result["fields"][key])

    def test_conflicting_suggestion_does_not_replace_rule(self):
        result = self.sample("""Bid deadline 20 March 2027.
All proposals must reach our office before 19 March 2027 at 14:30.""")
        dates = result["fields"]["deadline"]
        self.assertEqual([x["extractor"] for x in dates], ["rules", "semantic"])
        self.assertTrue(all(x["review"] for x in dates))


if __name__ == "__main__":
    unittest.main()
