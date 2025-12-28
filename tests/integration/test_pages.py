import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.database.pages import replace_pages


class PageIndexTests(unittest.TestCase):
    def test_replacement_discards_stale_pages_only_for_selected_notice(self):
        with closing(sqlite3.connect(":memory:")) as db:
            replace_pages(db, "A", [("A", "old.pdf", 1, "old")])
            replace_pages(db, "B", [("B", "keep.pdf", 1, "keep")])
            replace_pages(db, "A", [("A", "new.pdf", 1, "new")])
            self.assertEqual(
                db.execute("SELECT text FROM document_pages ORDER BY tender_id").fetchall(),
                [("new",), ("keep",)],
            )
