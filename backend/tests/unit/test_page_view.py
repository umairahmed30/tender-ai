"""Test file names from headings, and quotations on a page. Uses invented text only."""

import unittest
from unittest.mock import patch

from tender_ai.documents import page_view
from tender_ai.documents.document_kind import document_kind, document_labels


class DocumentKindTests(unittest.TestCase):
    def test_headings(self):
        for text, kind in (
            ("COMUNE DI PROVA\nDISCIPLINARE DI GARA\nOggetto: pulizie", "Disciplinare di gara"),
            ("Allegato 2 – Capitolato speciale d'appalto", "Capitolato"),
            ("MODELLO OFFERTA ECONOMICA\n(punto 11 del Disciplinare di gara)", "Offerta economica"),
            ("SCHEMA DI CONTRATTO", "Schema di contratto"),
            ("AVVISO DI RETTIFICA", "Rettifica"),
            ("GARA PER LA FORNITURA IN\nACCORDO QUADRO DI PROTESI", ""),
            ("Il capitolato e il disciplinare devono essere firmati.", ""),
            ("disciplinare di gara, come previsto dalla norma", ""),
            ("", ""),
        ):
            with self.subTest(text=text):
                self.assertEqual(document_kind(text), kind)

    def test_only_coded_names_are_replaced(self):
        labels = document_labels(
            {
                "d/buyer-aa11.pdf": "DICHIARAZIONE",
                "d/buyer-bb22.pdf": "DICHIARAZIONE",
                "d/buyer-cc33.pdf": "DISCIPLINARE DI GARA",
                "d/buyer-dd44.pdf": None,
                "d/manual-0a1b2c3d-bando.pdf": "BANDO DI GARA",
            }
        )
        self.assertEqual(
            list(labels.values()),
            ["Dichiarazione 1", "Dichiarazione 2", "Disciplinare di gara", "buyer-dd44.pdf", "bando.pdf"],
        )


class QuoteTests(unittest.TestCase):
    def marks(self, words, quote):
        with patch.object(page_view, "page_words", return_value=words):
            return page_view.quote_marks("a.pdf", 1, quote)

    def test_each_line_of_a_quotation_gets_one_box(self):
        first = [
            (word, [0.1 * i, 0.10, 0.1 * i + 0.08, 0.12])
            for i, word in enumerate("una penale pari allo".split())
        ]
        second = [
            (word, [0.1 * i, 0.13, 0.1 * i + 0.08, 0.15]) for i, word in enumerate("0,5‰ per giorno".split())
        ]
        found = self.marks(
            [("Art.", [0, 0, 0.1, 0.02]), *first, *second], "«una penale pari allo 0,5‰\nper giorno»"
        )
        self.assertEqual([mark["box"] for mark in found], [[0.0, 0.1, 0.38, 0.12], [0.0, 0.13, 0.28, 0.15]])

    def test_a_few_equal_words_are_not_the_quotation(self):
        words = [(word, [0, 0, 1, 1]) for word in "ai sensi della legge".split()]
        self.assertEqual(self.marks(words, "il termine ai sensi della norma scade domani"), [])
        self.assertEqual(self.marks([], "a b c"), [])
        self.assertEqual(self.marks(words, "…"), [])


if __name__ == "__main__":
    unittest.main()
