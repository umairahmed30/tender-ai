import json
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.database.pages import replace_pages
from tender_ai.rag.ask import ensure_pages


class PageIndexTests(unittest.TestCase):
    def test_ask_reindexes_when_saved_pdf_changes(self):
        with TemporaryDirectory() as folder, closing(sqlite3.connect(":memory:")) as db:
            pdf = Path(folder) / "buyer.pdf"
            pdf.write_bytes(b"first")

            def index(database, tender_id, paths):
                replace_pages(database, tender_id, [(tender_id, str(paths[0]), 1, paths[0].read_text())])

            with patch("tender_ai.rag.ask.index_pages", side_effect=index) as mock_index:
                ensure_pages(db, "A", json.dumps([str(pdf)]))
                ensure_pages(db, "A", json.dumps([str(pdf)]))
                self.assertEqual(mock_index.call_count, 1)
                pdf.write_bytes(b"second")
                ensure_pages(db, "A", json.dumps([str(pdf)]))
                self.assertEqual(mock_index.call_count, 2)
                self.assertEqual(db.execute("SELECT text FROM document_pages").fetchone()[0], "second")

    def test_replacement_discards_stale_pages_only_for_selected_notice(self):
        with closing(sqlite3.connect(":memory:")) as db:
            replace_pages(db, "A", [("A", "old.pdf", 1, "old")])
            replace_pages(db, "B", [("B", "keep.pdf", 1, "keep")])
            replace_pages(db, "A", [("A", "new.pdf", 1, "new")])
            self.assertEqual(
                db.execute("SELECT text FROM document_pages ORDER BY tender_id").fetchall(),
                [("new",), ("keep",)],
            )

    def test_ensure_pages_accepts_non_pdf_supported_documents(self):
        with TemporaryDirectory() as folder, closing(sqlite3.connect(":memory:")) as db:
            document = Path(folder) / "disciplinare.txt"
            document.write_text("Termine ultimo per la presentazione delle offerte.", encoding="utf-8")

            def index(database, tender_id, paths):
                replace_pages(database, tender_id, [(tender_id, str(paths[0]), 1, paths[0].read_text())])

            with patch("tender_ai.rag.ask.index_pages", side_effect=index) as mock_index:
                ensure_pages(db, "A", json.dumps([str(document)]))
            self.assertEqual(mock_index.call_count, 1)
            self.assertEqual(
                db.execute("SELECT path, text FROM document_pages").fetchone(),
                (str(document), "Termine ultimo per la presentazione delle offerte."),
            )

    def test_ensure_pages_rejects_unsupported_only_documents(self):
        with TemporaryDirectory() as folder, closing(sqlite3.connect(":memory:")) as db:
            archive = Path(folder) / "documenti.zip"
            archive.write_bytes(b"zip")
            with self.assertRaisesRegex(ValueError, "no downloaded PDFs or supported documents"):
                ensure_pages(db, "A", json.dumps([str(archive)]))
