"""Unit tests for query expansion, chunking, hybrid retrieval and cited answers."""

import math
import os
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.database.chunks import ensure_schema, is_current, pages_fingerprint, replace_chunks
from tender_ai.rag.answer import (
    answer_question,
    extractive_answer,
    has_valid_citation,
    join_wrapped,
    llm_answer,
    split_sentences_reflowed,
    text_blocks,
)
from tender_ai.rag.chunking import chunk_pages, word_chunks
from tender_ai.rag.query import (
    anchor_match,
    avoid_penalty,
    expand_question,
    fold,
    lexical_score,
)
from tender_ai.rag.semantic_search import (
    blob_to_vector,
    build_index,
    load_pages,
    search,
    vector_to_blob,
)


class FakeEncoder:
    """Deterministic small-vector encoder for tests without model weights."""

    def __init__(self, rules=(), default=(0.0, 1.0, 0.0), model_id="fake-v1"):
        self.rules = [(needle.casefold(), vector) for needle, vector in rules]
        self.default = default
        self.model_id = model_id
        self.calls = []

    def encode(self, texts):
        """Record texts and return normalized vectors matched by substring rules."""
        self.calls.append(list(texts))
        vectors = []
        for text in texts:
            lowered = text.casefold()
            vector = next(
                (values for needle, values in self.rules if needle in lowered),
                self.default,
            )
            norm = math.sqrt(sum(value * value for value in vector)) or 1.0
            vectors.append([value / norm for value in vector])
        return vectors


def memory_db(pages):
    """Create an in-memory database with ``document_pages`` rows."""
    db = sqlite3.connect(":memory:")
    db.execute(
        """CREATE TABLE document_pages (
            tender_id TEXT NOT NULL,
            path TEXT NOT NULL,
            page INTEGER NOT NULL,
            text TEXT NOT NULL,
            PRIMARY KEY (tender_id, path, page))"""
    )
    db.executemany("INSERT INTO document_pages VALUES (?, ?, ?, ?)", pages)
    return db


def make_hit(text, *, source="docs/disciplinare.pdf", page=18, score=1.0):
    """Build a retrieval hit in the shape produced by ``search``."""
    name = Path(source).name
    return {
        "tender_id": "T-2026",
        "source": source,
        "page": page,
        "chunk": 0,
        "text": text,
        "semantic_score": 0.9,
        "lexical_score": 0.8,
        "has_hint": True,
        "anchored": True,
        "score": score,
        "label": f"{name}, p. {page}",
    }


class QueryTests(unittest.TestCase):
    def test_fold_and_weighted_lexical_score(self):
        self.assertEqual(fold("  Società dell’Appalto  "), "societa dell appalto")
        deadline = expand_question("What is the bid submission deadline?")
        self.assertEqual(deadline.topic, "deadline")
        self.assertIn(r"\d{1,2}", deadline.hint)
        self.assertIn("chiarimenti", deadline.avoid)
        self.assertIn("rendicontazione", deadline.avoid)
        self.assertIsNone(deadline.strong_anchor)
        relevant = lexical_score("Termine ultimo per la presentazione delle offerte", deadline.terms)
        self.assertGreater(relevant, 0.2)
        self.assertEqual(lexical_score("Who won the World Cup?", deadline.terms), 0.0)

    def test_specific_topic_wins_over_generic_deadline_words(self):
        clarification = expand_question("When is the deadline for clarification questions?")
        self.assertEqual(clarification.topic, "clarification_deadline")
        self.assertIn("presentazione delle offerte", clarification.avoid)
        self.assertRegex("28/12/2026 12:00", clarification.hint)
        value = expand_question("What is the estimated contract value?")
        self.assertEqual(value.topic, "value")
        self.assertIn("importo complessivo dell appalto", value.terms)
        self.assertIn("importo complessivo dell appalto", value.strong_anchor)
        bid_guarantee = expand_question("What is the bid guarantee?")
        self.assertEqual(bid_guarantee.strong_anchor, r"garanzia provvisoria|cauzione provvisoria")
        performance = expand_question("What is the performance guarantee?")
        self.assertEqual(performance.strong_anchor, r"garanzia definitiva")

    def test_subject_strong_anchor_matches_object_clause(self):
        subject = expand_question("What is the object of the contract?")
        self.assertEqual(subject.topic, "subject")
        self.assertEqual(
            subject.strong_anchor, r"articolo 1 oggetto|oggetto principale dell appalto|ha per oggetto"
        )
        self.assertTrue(anchor_match("L’appalto ha per oggetto il servizio.", subject.strong_anchor))
        self.assertTrue(anchor_match("ARTICOLO 1 - OGGETTO, LUOGO DELLA PRESTAZIONE", subject.anchor))
        self.assertFalse(anchor_match("Documento generico", subject.strong_anchor))

    def test_avoid_penalty_counts_whole_phrases(self):
        deadline = expand_question("What is the bid submission deadline?")
        self.assertEqual(avoid_penalty("Termine ultimo per la presentazione", deadline.avoid), 0)
        self.assertEqual(
            avoid_penalty("Termine per la richiesta di chiarimenti; scaduto", deadline.avoid),
            2,
        )
        self.assertEqual(avoid_penalty("termine", ()), 0)


class ChunkingTests(unittest.TestCase):
    def test_word_chunks_overlap_and_finish_on_last_window(self):
        self.assertEqual(
            word_chunks("one two three four five", size=3, overlap=1),
            ["one two three", "three four five"],
        )
        self.assertEqual(word_chunks("", size=3, overlap=1), [])
        self.assertEqual(word_chunks("one two", size=3, overlap=1), ["one two"])

    def test_word_chunks_reject_invalid_windows(self):
        for size, overlap in [(0, 0), (3, 3), (3, -1), (1, 1)]:
            with self.assertRaises(ValueError):
                word_chunks("alpha beta", size=size, overlap=overlap)

    def test_chunk_pages_keeps_page_and_chunk_numbers(self):
        rows = chunk_pages(
            [("docs/a.pdf", 1, "one two three"), ("docs/a.pdf", 2, "four")],
            size=2,
            overlap=0,
        )
        self.assertEqual(
            rows,
            [
                ("docs/a.pdf", 1, 0, "one two"),
                ("docs/a.pdf", 1, 1, "three"),
                ("docs/a.pdf", 2, 0, "four"),
            ],
        )

    def test_chunk_schema_tracks_fingerprint_model_and_tender(self):
        db = sqlite3.connect(":memory:")
        ensure_schema(db)
        pages = [("docs/a.pdf", 1, "hello world")]
        fingerprint = pages_fingerprint(pages)
        vector = vector_to_blob([0.6, 0.8])
        replace_chunks(
            db,
            "A",
            [("docs/a.pdf", 1, 0, "hello world", vector)],
            model="model-a",
            fingerprint=fingerprint,
        )
        replace_chunks(
            db,
            "B",
            [("docs/b.pdf", 1, 0, "keep me", vector)],
            model="model-a",
            fingerprint="other",
        )
        self.assertTrue(is_current(db, "A", fingerprint, "model-a"))
        self.assertFalse(is_current(db, "A", fingerprint, "model-b"))
        self.assertFalse(is_current(db, "A", "changed", "model-a"))
        self.assertFalse(is_current(db, "missing", fingerprint, "model-a"))

        replace_chunks(
            db,
            "A",
            [("docs/new.pdf", 2, 0, "new text", vector)],
            model="model-a",
            fingerprint="new",
        )
        self.assertEqual(
            db.execute("SELECT path, page, text FROM page_chunks WHERE tender_id = 'A'").fetchall(),
            [("docs/new.pdf", 2, "new text")],
        )
        self.assertEqual(
            db.execute("SELECT text FROM page_chunks WHERE tender_id = 'B'").fetchall(),
            [("keep me",)],
        )
        stored = blob_to_vector(
            db.execute("SELECT embedding FROM page_chunks WHERE tender_id = 'A'").fetchone()[0]
        )
        self.assertEqual([round(value, 3) for value in stored], [0.6, 0.8])


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.db = memory_db(
            [
                (
                    "T-2026",
                    "docs/disciplinare.pdf",
                    18,
                    "Termine ultimo per la presentazione delle offerte: 11/01/2027 12:00.",
                ),
                (
                    "T-2026",
                    "docs/disciplinare.pdf",
                    19,
                    "Apertura seduta pubblica il giorno 12/01/2027 14:00.",
                ),
                ("T-2026", "docs/altro.pdf", 1, "Documento generico senza date rilevanti."),
                (
                    "OTHER-2026",
                    "docs/other.pdf",
                    1,
                    "Termine ultimo per la presentazione delle offerte: 11/01/2027 12:00.",
                ),
            ]
        )
        self.addCleanup(self.db.close)
        self.encoder = FakeEncoder(
            rules=[
                ("bid submission deadline", (1.0, 0.0, 0.0)),
                ("termine ultimo", (0.8, 0.6, 0.0)),
                ("apertura seduta", (0.5, 0.85, 0.0)),
                ("documento generico", (0.0, 0.0, 1.0)),
                ("other.pdf", (0.99, 0.99, 0.0)),
            ]
        )

    def test_build_index_reuses_and_refreshes_chunks(self):
        count = build_index(self.db, "T-2026", self.encoder)
        self.assertEqual(count, 3)
        calls = len(self.encoder.calls)
        self.assertEqual(build_index(self.db, "T-2026", self.encoder), count)
        self.assertEqual(len(self.encoder.calls), calls)
        self.assertEqual(build_index(self.db, "T-2026", self.encoder, refresh=True), count)
        self.assertGreater(len(self.encoder.calls), calls)

        new_encoder = FakeEncoder(model_id="fake-v2")
        self.assertEqual(build_index(self.db, "T-2026", new_encoder), count)
        self.assertEqual(len(new_encoder.calls), 1)
        fingerprint = pages_fingerprint(load_pages(self.db, "T-2026"))
        self.assertTrue(is_current(self.db, "T-2026", fingerprint, "fake-v2"))

    def test_search_ranks_lexical_and_hint_evidence_within_tender(self):
        build_index(self.db, "T-2026", self.encoder)
        build_index(self.db, "OTHER-2026", self.encoder)
        hits = search(
            self.db, "What is the bid submission deadline?", self.encoder, tender_id="T-2026", top_k=2
        )
        self.assertEqual(len(hits), 2)
        top = hits[0]
        self.assertEqual(top["tender_id"], "T-2026")
        self.assertEqual(top["page"], 18)
        self.assertEqual(top["label"], "disciplinare.pdf, p. 18")
        self.assertTrue(top["has_hint"])
        self.assertGreater(top["lexical_score"], 0)
        self.assertGreaterEqual(top["score"], top["semantic_score"])
        unfiltered = search(self.db, "What is the bid submission deadline?", self.encoder, top_k=10)
        self.assertIn("OTHER-2026", {hit["tender_id"] for hit in unfiltered})

    def test_subject_anchor_bonus_prefers_object_clause_page(self):
        db = memory_db(
            [
                (
                    "T-2026",
                    "docs/contract.pdf",
                    8,
                    "L’appalto ha per oggetto il servizio di aggiornamento dell’inventario.",
                ),
                (
                    "T-2026",
                    "docs/contract.pdf",
                    14,
                    "Contratto collettivo nazionale per i lavoratori del settore.",
                ),
            ]
        )
        self.addCleanup(db.close)
        encoder = FakeEncoder(
            rules=[
                ("object of the contract", (1.0, 0.0, 0.0)),
                ("inventario", (0.5, 0.866, 0.0)),
                ("lavoratori", (0.7, 0.714, 0.0)),
            ]
        )
        build_index(db, "T-2026", encoder)
        hits = search(db, "What is the object of the contract?", encoder, tender_id="T-2026")
        self.assertEqual(hits[0]["page"], 8)
        self.assertTrue(hits[0]["anchored"])
        self.assertFalse(hits[1]["anchored"])

    def test_search_returns_empty_without_embeddings(self):
        self.assertEqual(search(self.db, "deadline", self.encoder), [])


class AnswerTests(unittest.TestCase):
    def test_text_blocks_skip_table_of_contents_and_join_wrapped_lines(self):
        page = """OGGETTO DELL’APPALTO ........ 4
        L’appalto ha per oggetto il servizio di
        aggiornamento dell’inventario.

        Nuovo paragrafo."""
        blocks = text_blocks(page)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(len(join_wrapped(blocks[0])), 1)
        self.assertIn("servizio di aggiornamento", join_wrapped(blocks[0])[0])

    def test_sentence_split_keeps_abbreviations_and_parentheticals(self):
        text = (
            "Si applica l’art. 108 del Codice (d.a. 97/gab del 25/06/2012). "
            "Il documento A.R.AL. resta valido. "
            "Ultima frase."
        )
        sentences = split_sentences_reflowed(text)
        self.assertEqual(len(sentences), 3)
        self.assertIn("(d.a. 97/gab del 25/06/2012).", sentences[0])
        self.assertIn("A.R.AL. resta valido.", sentences[1])

    def test_extractive_answer_returns_cited_span_and_avoids_distractor(self):
        hits = [
            make_hit(
                "Termine per la richiesta di chiarimenti 28/12/2026 12:00.\n\n"
                "Termine ultimo per la presentazione delle offerte: 11/01/2027 12:00.",
                page=18,
            )
        ]
        encoder = FakeEncoder(
            rules=[
                ("bid submission deadline", (1.0, 0.0, 0.0)),
                ("11/01/2027", (0.95, 0.31, 0.0)),
                ("28/12/2026", (0.1, 0.99, 0.0)),
            ],
            default=(0.0, 0.0, 1.0),
        )
        answer, citations = extractive_answer("What is the bid submission deadline?", hits, encoder)
        self.assertIn("11/01/2027", answer)
        self.assertIn("disciplinare.pdf, p. 18", answer)
        self.assertEqual(len(citations), 1)
        self.assertEqual(citations[0]["page"], 18)
        self.assertIn("11/01/2027", citations[0]["excerpt"])

    def test_strong_subject_anchor_beats_generic_oggetto_clause(self):
        hits = [
            make_hit(
                "L’aggiudicatario garantisce il contratto collettivo relativo all’oggetto dell’appalto.",
                source="docs/disciplinare.pdf",
                page=14,
            ),
            make_hit(
                "L’appalto ha per oggetto il servizio di aggiornamento dell’inventario.",
                source="docs/disciplinare.pdf",
                page=8,
            ),
        ]
        encoder = FakeEncoder(
            rules=[
                ("object of the contract", (1.0, 0.0, 0.0)),
                ("aggiudicatario", (0.5, 0.866, 0.0)),
                ("inventario", (0.1, 0.995, 0.0)),
            ],
            default=(0.0, 0.0, 1.0),
        )
        answer, citations = extractive_answer("What is the object of the contract?", hits, encoder)
        self.assertIn("inventario", answer)
        self.assertEqual([citation["page"] for citation in citations], [8])

    def test_answer_question_extracts_or_refuses_off_topic(self):
        db = memory_db(
            [
                (
                    "T-2026",
                    "docs/disciplinare.pdf",
                    18,
                    "Termine ultimo per la presentazione delle offerte: 11/01/2027 12:00.",
                ),
                ("T-2026", "docs/altro.pdf", 1, "Football match results from 2022."),
            ]
        )
        self.addCleanup(db.close)
        encoder = FakeEncoder(
            rules=[
                ("bid submission deadline", (1.0, 0.0, 0.0)),
                ("11/01/2027", (0.95, 0.05, 0.0)),
                ("world cup", (0.1, 0.9, 0.0)),
            ],
            default=(0.0, 0.0, 1.0),
        )
        build_index(db, "T-2026", encoder)
        result = answer_question(db, "What is the bid submission deadline?", encoder, tender_id="T-2026")
        self.assertEqual(result["mode"], "extractive")
        self.assertFalse(result["low_confidence"])
        self.assertIn("11/01/2027", result["answer"])
        self.assertEqual(result["citations"][0]["page"], 18)

        refused = answer_question(db, "Who won the 2022 World Cup?", encoder, tender_id="T-2026")
        self.assertEqual(refused["mode"], "refusal")
        self.assertTrue(refused["low_confidence"])
        self.assertEqual(refused["citations"], [])
        self.assertIn("Not enough evidence", refused["answer"])

    def test_llm_citation_validation_and_fallback(self):
        hits = [make_hit("Termine ultimo 11/01/2027.", source="docs/d.pdf", page=18)]
        self.assertTrue(has_valid_citation("Scade [d.pdf, p. 18].", hits))
        self.assertFalse(has_valid_citation("Scade [d.pdf, p. 19].", hits))
        self.assertFalse(has_valid_citation("Scade senza fonte.", hits))

        class Response:
            def __init__(self, content):
                self.content = content

            def raise_for_status(self):
                return None

            def json(self):
                return {"choices": [{"message": {"content": self.content}}]}

        def valid_request(endpoint, headers, json, timeout):
            return Response("La scadenza è l’11/01/2027 [d.pdf, p. 18].")

        with patch.dict(
            os.environ,
            {"TENDER_LLM_API_KEY": "test", "TENDER_LLM_MODEL": "test-model"},
            clear=False,
        ):
            request = patch("requests.post", return_value=Response("no citation"))
            with request:
                self.assertIsNone(llm_answer("When is the deadline?", hits))
            self.assertIsNone(
                llm_answer("When is the deadline?", [hits[0]], request=lambda *a, **k: Response("no"))
            )
            answer = llm_answer("When is the deadline?", hits, request=valid_request)
            self.assertIn("11/01/2027", answer)

            db = memory_db(
                [
                    (
                        "T-2026",
                        "docs/d.pdf",
                        18,
                        "Termine ultimo per la presentazione delle offerte: 11/01/2027 12:00.",
                    )
                ]
            )
            self.addCleanup(db.close)
            encoder = FakeEncoder(
                rules=[
                    ("bid submission deadline", (1.0, 0.0, 0.0)),
                    ("11/01/2027", (0.95, 0.05, 0.0)),
                ],
                default=(0.0, 0.0, 1.0),
            )
            build_index(db, "T-2026", encoder)
            llm = answer_question(
                db,
                "What is the bid submission deadline?",
                encoder,
                tender_id="T-2026",
                use_llm=True,
                request=valid_request,
            )
            self.assertEqual(llm["mode"], "llm")
            self.assertEqual(llm["citations"][0]["page"], 18)

            fallback = answer_question(
                db,
                "What is the bid submission deadline?",
                encoder,
                tender_id="T-2026",
                use_llm=True,
                request=lambda *a, **k: Response("missing page"),
            )
            self.assertEqual(fallback["mode"], "extractive_fallback")
            self.assertIn("11/01/2027", fallback["answer"])


if __name__ == "__main__":
    unittest.main()
