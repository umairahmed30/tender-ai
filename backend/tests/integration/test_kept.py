"""Test that kept results never outlive a change of the notices."""

import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tender_ai.database import kept
from tender_ai.database.connection import database
from tender_ai.database.notices import details
from tender_ai.ted.notice_details import create_table


class KeptTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.db"
        patcher = patch("tender_ai.database.connection.DB_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        with database(initialize=True) as db:
            create_table(db)
            self.write(db, 1)
        self.value()  # Adds the counter.

    def write(self, db, value):
        notice = json.dumps({"estimated-value-proc": str(value)})
        db.execute("INSERT OR REPLACE INTO notice_details VALUES ('1', '1', ?, '[]', 'x')", (notice,))

    def value(self):
        with database(initialize=True) as db:
            return details(db)["1"]["estimated_value"]

    def test_the_result_is_kept_until_another_program_changes_a_notice(self):
        self.assertEqual(self.value(), 1)
        with patch("tender_ai.database.notices.durations") as work:
            self.value()
            work.assert_not_called()
        other = sqlite3.connect(self.path)
        self.write(other, 2)
        self.assertEqual(self.value(), 1)  # Not saved yet.
        other.commit()
        self.assertEqual(self.value(), 2)
        other.execute("UPDATE notice_details SET notice='{}'")
        other.commit()
        other.close()
        self.assertIsNone(self.value())

    def test_changes_that_are_taken_back_are_not_kept(self):
        with self.assertRaises(ZeroDivisionError), database() as db:
            self.write(db, 5)
            self.assertEqual(details(db)["1"]["estimated_value"], 5)
            1 / 0
        self.assertEqual(self.value(), 1)
        with database() as db:
            self.write(db, 6)
        self.assertEqual(self.value(), 6)

    def test_pages_open_while_another_program_writes(self):
        with sqlite3.connect(self.path) as db:
            for name in ("details_insert", "details_update", "details_delete"):
                db.execute(f"DROP TRIGGER count_notice_{name}")
            db.execute("DROP TRIGGER count_tenders_insert")
            db.execute("DROP TRIGGER count_tenders_delete")
            db.execute("DROP TABLE notice_changes")
        writer = sqlite3.connect(self.path, isolation_level=None)
        writer.execute("BEGIN IMMEDIATE")
        with sqlite3.connect(self.path) as db:
            self.assertEqual(details(db)["1"]["estimated_value"], 1)
            self.assertIsNone(kept._version(db))
        writer.execute("ROLLBACK")
        writer.close()
        self.value()
        with database() as db:
            self.assertIsNotNone(kept._version(db))


if __name__ == "__main__":
    unittest.main()
