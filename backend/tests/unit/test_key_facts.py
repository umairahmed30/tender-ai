"""Test the comparison of the documents with the official notice, on invented text."""

import sqlite3
import unittest
from unittest.mock import patch

from tender_ai.extraction import key_facts

BANDO = (
    "Codice CPV principale: 90910000-9. Il valore globale stimato dell’appalto è pari ad € 2.500.000,00. "
    "Le offerte devono pervenire entro e non oltre le ore 12:00 del giorno 25 gennaio 2027."
)


def answers(*values, quote="Valore globale stimato"):
    return [dict(value=value, quote=quote, source="d/a.pdf", page=1) for value in values]


class CompareTests(unittest.TestCase):
    def state(self, field, found, **official):
        lines = key_facts.compare({field: found}, **official)
        line = next(line for line in lines if line["field"] == field)
        return line["state"], line["answer"] and line["answer"]["value"]

    def test_deadlines(self):
        history = [
            dict(deadline="2027-01-11 12:00", published="2026-12-01"),
            dict(deadline="2027-01-25 12:00", published="2026-12-20"),
        ]
        now = dict(deadline="2027-01-25 12:00", history=history, published="2026-12-20")
        for found, expected in (
            (["2027-01-25 12:00"], ("same", "2027-01-25 12:00")),
            (["2027-01-25"], ("same", "2027-01-25")),
            (["2027-01-11 12:00", "2027-01-25"], ("same", "2027-01-25")),
            (["2027-01-11 12:00"], ("earlier", "2027-01-11 12:00")),
            (["2027-01-25 10:00"], ("different", "2027-01-25 10:00")),
            (["2027-01-20 13:00"], ("different", "2027-01-20 13:00")),
            # The date of a law is no deadline.
            (["2006-04-11"], ("missing", None)),
            ([], ("missing", None)),
        ):
            with self.subTest(found=found):
                self.assertEqual(self.state("deadline", answers(*found), **now), expected)
        self.assertEqual(self.state("deadline", answers("2027-01-20"))[0], "documents_only")

    def test_values(self):
        self.assertEqual(self.state("contract_value", answers("2499999.60"), value=2500000.0)[0], "same")
        self.assertEqual(self.state("contract_value", answers("1000000"), value=2500000.0)[0], "different")
        # An amount without clear words can be one lot or one year, so it is no contradiction.
        lot = answers("1000000", quote="Importo del lotto 1")
        self.assertEqual(self.state("contract_value", lot, value=2500000.0), ("missing", None))

    def test_codes(self):
        self.assertEqual(self.state("cpv", answers("90911000-2"), cpv=["90910000"])[0], "same")
        self.assertEqual(self.state("cpv", answers("55523100-3"), cpv=["90910000"])[0], "different")


class LoadTests(unittest.TestCase):
    def test_facts_are_read_once_and_again_after_a_change(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        pages = [("d/bando.pdf", 1, BANDO), ("d/ted-notice.txt", 1, "Termine 01/01/2030")]
        with patch.object(key_facts, "notice_answers", wraps=key_facts.notice_answers) as read:
            first = key_facts.load_facts(db, "1-2026", pages)
            self.assertEqual(key_facts.load_facts(db, "1-2026", pages), first)
            self.assertEqual(read.call_count, 1)
            key_facts.load_facts(db, "1-2026", [("d/bando.pdf", 1, BANDO + " Nuovo.")])
            self.assertEqual(read.call_count, 2)
        self.assertEqual(first["deadline"][0]["value"], "2027-01-25 12:00")
        self.assertEqual(first["contract_value"][0]["value"], "2500000.00")
        self.assertEqual(first["cpv"][0]["value"], "90910000-9")
        # Our own summary of the notice must not confirm itself.
        self.assertEqual(key_facts.load_facts(db, "2-2026", pages[1:]), {})


if __name__ == "__main__":
    unittest.main()
