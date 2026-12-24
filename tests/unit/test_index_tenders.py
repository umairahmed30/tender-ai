"""Tests for batch page extraction and chunk indexing."""

import json
import math
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.database.connection import database
from tender_ai.database.pages import replace_pages
from tender_ai.rag.index_tenders import index_saved_documents, saved_documents, saved_pdfs


class FakeEncoder:
    """Small deterministic encoder for indexing tests."""

    model_id = "fake-index-v1"

    def __init__(self):
        self.calls = 0

    def encode(self, texts):
        self.calls += 1
        vectors = []
        for text in texts:
            values = [float(len(text)), 1.0]
            norm = math.sqrt(sum(value * value for value in values)) or 1.0
            vectors.append([value / norm for value in values])
        return vectors


class IndexTendersTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.db_path = self.folder / "test.db"
        patch_path = patch("tender_ai.database.connection.DB_PATH", self.db_path)
        patch_path.start()
        self.addCleanup(patch_path.stop)

        self.pdf = self.folder / "disciplinare.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 fixture")
        with database(initialize=True) as db:
            for tender_id, publication_date, local_paths in (
                ("A-2026", "2026-12-12", json.dumps([str(self.pdf)])),
                ("B-2026", "2026-12-11", json.dumps([str(self.folder / "missing.pdf")])),
                ("C-2026", "2026-12-10", "[]"),
            ):
                db.execute(
                    "INSERT INTO tenders (tender_id, source, publication_date, local_paths) "
                    "VALUES (?, 'ted', ?, ?)",
                    (tender_id, publication_date, local_paths),
                )

    def write_pages(self, db, tender_id, paths):
        replace_pages(
            db,
            tender_id,
            [(tender_id, str(paths[0]), 1, "Termine ultimo per la presentazione delle offerte.")],
        )

    def test_batch_extracts_embeds_and_reuses_unchanged_tenders(self):
        encoder = FakeEncoder()
        with patch("tender_ai.rag.ask.index_pages", side_effect=self.write_pages) as mock_index:
            with database(initialize=True) as db:
                results = index_saved_documents(db, encoder)

                self.assertEqual(
                    [item["status"] for item in results],
                    ["indexed", "error"],
                )
                indexed = results[0]
                self.assertEqual(indexed["tender_id"], "A-2026")
                self.assertEqual(indexed["pages"], 1)
                self.assertEqual(indexed["chunks"], 1)
                self.assertIn("Cannot read a saved PDF", results[1]["error"])
                self.assertEqual(mock_index.call_count, 1)

                calls = encoder.calls
                again = index_saved_documents(db, encoder)
                self.assertEqual(again[0]["chunks"], 1)
                self.assertEqual(mock_index.call_count, 1)
                self.assertEqual(encoder.calls, calls)

                refreshed = index_saved_documents(db, encoder, refresh=True)
                self.assertEqual(refreshed[0]["chunks"], 1)
                self.assertEqual(mock_index.call_count, 2)
                self.assertGreater(encoder.calls, calls)

    def test_limit_extract_only_and_selection(self):
        encoder = FakeEncoder()
        with patch("tender_ai.rag.ask.index_pages", side_effect=self.write_pages) as mock_index:
            with database(initialize=True) as db:
                pages_only = index_saved_documents(db, None, tender_id="A-2026")
                self.assertEqual(
                    pages_only,
                    [
                        {
                            "tender_id": "A-2026",
                            "status": "indexed",
                            "pages": 1,
                            "chunks": None,
                        }
                    ],
                )
                self.assertEqual(encoder.calls, 0)
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                self.assertNotIn("page_chunks", tables)
                self.assertEqual(mock_index.call_count, 1)

                limited = index_saved_documents(db, encoder, limit=1)
                self.assertEqual([item["tender_id"] for item in limited], ["A-2026"])
                with self.assertRaises(ValueError):
                    index_saved_documents(db, encoder, limit=0)
                self.assertEqual(index_saved_documents(db, encoder, tender_id="missing"), [])

    def test_saved_documents_accepts_supported_non_pdf_files(self):
        paths = json.dumps(
            [
                str(self.folder / "disciplinare.PDF"),
                str(self.folder / "allegato.txt"),
                str(self.folder / "prezzi.xlsx"),
                str(self.folder / "documenti.zip"),
            ]
        )
        self.assertEqual(
            [path.name for path in saved_documents(paths)],
            ["disciplinare.PDF", "allegato.txt", "prezzi.xlsx"],
        )
        self.assertEqual([path.name for path in saved_pdfs(paths)], ["disciplinare.PDF"])
        self.assertEqual(saved_documents("not json"), [])

    def test_each_tender_is_committed_before_the_batch_ends(self):
        encoder = FakeEncoder()
        observed = {}

        def write_pages(db, tender_id, paths):
            replace_pages(
                db,
                tender_id,
                [(tender_id, str(paths[0]), 1, "Termine ultimo per la presentazione delle offerte.")],
            )

        with patch("tender_ai.rag.ask.index_pages", side_effect=write_pages):
            with database(initialize=True) as db:
                db.execute(
                    "INSERT INTO tenders (tender_id, source, publication_date, local_paths) "
                    "VALUES ('D-2026', 'ted', '2026-12-09', ?)",
                    (json.dumps([str(self.pdf)]),),
                )
                index_saved_documents(db, encoder, tender_id="A-2026")
                # The first tender's pages are visible to another connection before the outer transaction ends.
                with database(read_only=True) as reader:
                    observed["pages"] = reader.execute(
                        "SELECT COUNT(*) FROM document_pages WHERE tender_id = 'A-2026'"
                    ).fetchone()[0]
        self.assertEqual(observed, {"pages": 1})


if __name__ == "__main__":
    unittest.main()
