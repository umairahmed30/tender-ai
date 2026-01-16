import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.extraction.extract import extract
from tender_ai.reports.check_fields import summarize


class FieldTests(unittest.TestCase):
    def sample(self, text):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "sample.txt"
            file.write_text(text)
            result = extract([file])
            summarize("example", [file], result)
            return result["fields"]

    def test_experience_threshold_is_not_price(self):
        fields = self.sample("""Importo massimo in A.Q. a base d’asta € 1.820.382,69
Aver eseguito servizi analoghi
negli ultimi 10 anni per un
Requisiti di importo complessivo del servizio di almeno € 500.000,00""")
        self.assertEqual([m["value"] for m in fields["contract_value"]], ["€ 1.820.382,69"])
        self.assertIn("500.000,00", fields["eligibility"][0]["value"])

    def test_same_estimate_different_formats(self):
        fields = self.sample("Estimated value EUR 1,250,000.00\nValore stimato 1.250.000,00 €")
        self.assertEqual(len(fields["contract_value"]), 2)
        self.assertFalse(any(x["review"] for x in fields["contract_value"]))

    def test_empty_questionnaire_and_company_footer(self):
        fields = self.sample("""C.F./p.IVA e n. iscrizione al Registro Imprese di Pavia
Capitale sociale deliberato Euro 44.862.826
Fatturato specifico annuo
QUESTION
AMOUNT
di aver eseguito ponderatamente tutti i calcoli di propria convenienza""")
        self.assertFalse(fields["eligibility"])

    def test_maximum_amount_and_legal_threshold(self):
        fields = self.sample("""L’importo massimo di € 1.062.700,00 è un importo di accordo quadro
per le procedure di gara di valore stimato pari o superiore a 5.000.000,00 EUR""")
        self.assertEqual([x["basis"] for x in fields["contract_value"]], ["maximum amount"])

    def test_penalty_clause_and_criminal_record(self):
        self.assertFalse(self.sample("Decreto penale di condanna\nGaranzia del 2%")["penalties"])
        fields = self.sample("Per ritardi è prevista una penalità fissa del 2% della fornitura.")
        self.assertIn("2%", fields["penalties"][0]["value"])

    def test_bad_citation_fails_audit(self):
        result = extract([])
        result["fields"]["penalties"].append(dict(source="missing", page=1, evidence="fine", value="fine"))
        with self.assertRaises(ValueError):
            summarize("test", [], result)
