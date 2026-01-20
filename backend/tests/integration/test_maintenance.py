"""Test backups, saved rules, prepared answers and reading during an update."""

import json
import sqlite3
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tender_ai.database import connection
from tender_ai.database.connection import database
from tender_ai.database.pages import replace_pages
from tender_ai.extraction import requirements, saved_rules
from tender_ai.matching.engine import evaluate_database
from tender_ai.services import backup, prepare

CLAUSE = "Il concorrente deve essere in possesso della certificazione UNI EN ISO 9001 in corso di validità."
PROFILE = {"name": "Test", "services": {"cleaning": ["pulizia"]}}


class FakeEncoder:
    model = "fake"

    def __init__(self, fail_on=None):
        self.texts, self.fail_on = [], fail_on

    def encode(self, texts):
        if self.fail_on and any(self.fail_on in text for text in texts):
            raise RuntimeError("model problem")
        self.texts += texts
        return [[1.0, 0.0] for _ in texts]


class MaintenanceCase(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        patcher = patch.object(connection, "DB_PATH", self.folder / "test.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        requirements._CACHE.clear()
        self.add("1-2026", CLAUSE)

    def add(self, tender_id, text, files=("disciplinare.pdf",)):
        with database(initialize=True) as db:
            db.execute(
                "INSERT INTO tenders (tender_id, source, title, local_paths) VALUES (?, 'ted', ?, ?)",
                (tender_id, "Servizio di pulizia", json.dumps(list(files))),
            )
            replace_pages(db, tender_id, [(tender_id, files[0], 1, text)])

    def titles(self):
        with database() as db:
            return [row[0] for row in db.execute("SELECT title FROM tenders ORDER BY tender_id")]


class BackupTests(MaintenanceCase):
    def make(self, day):
        with patch.object(backup, "rome_now", return_value=f"2026-12-{day:02} 08:00"):
            return backup.make()

    def test_one_copy_a_day_and_only_the_newest_are_kept(self):
        self.assertIsNotNone(self.make(1))
        self.assertIsNone(self.make(1))
        other = backup.folder() / "before-restore.db"
        other.write_bytes(b"kept")
        for day in (2, 3, 4):
            self.make(day)
        names = [file.name for file in backup.backups()]
        self.assertEqual(names, [f"tenders-2026-12-0{day}.db" for day in (4, 3, 2)])
        self.assertTrue(other.exists())

    def test_restore_brings_the_content_back_and_can_be_undone(self):
        self.make(1)
        with database() as db:
            db.execute("UPDATE tenders SET title='Damaged'")
        # Another program may still have the database open.
        with database() as reader:
            reader.execute("SELECT 1 FROM tenders").fetchall()
            backup.restore("tenders-2026-12-01.db")
        self.assertEqual(self.titles(), ["Servizio di pulizia"])
        backup.restore("before-restore.db")
        self.assertEqual(self.titles(), ["Damaged"])

    def test_damaged_or_unknown_copies_change_nothing(self):
        self.make(1)
        (backup.folder() / "tenders-2026-12-02.db").write_bytes(b"not a database" * 100)
        for name in ("tenders-2026-12-02.db", "missing.db", "../test.db"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                backup.restore(name)
        self.assertEqual(self.titles(), ["Servizio di pulizia"])

    def test_a_full_disk_leaves_no_half_copy(self):
        with patch.object(backup.shutil, "disk_usage") as usage:
            usage.return_value.free = 1000
            with self.assertRaisesRegex(OSError, "disk space"):
                self.make(1)
        self.assertEqual(list(backup.folder().glob("*")), [])


class SharedDatabaseTests(MaintenanceCase):
    def test_pages_open_while_an_update_is_writing(self):
        with database(initialize=True) as writer:
            writer.execute("UPDATE tenders SET title='New'")
            # Not saved yet: readers get the old content at once.
            found = []
            thread = threading.Thread(target=lambda: found.append(self.titles()))
            thread.start()
            thread.join(5)
            self.assertEqual(found, [["Servizio di pulizia"]])
        self.assertEqual(self.titles(), ["New"])


class SavedRulesTests(MaintenanceCase):
    def evaluate(self):
        with database(initialize=True) as db:
            result = evaluate_database(db, PROFILE)[0]
        return next(signal for signal in result["signals"] if signal["name"] == "eligibility")

    def test_rules_survive_a_restart_until_text_or_code_changes(self):
        first = self.evaluate()
        self.assertIn("ISO 9001", str(first))
        requirements._CACHE.clear()
        with patch.object(requirements, "find_requirements", side_effect=AssertionError("read again")):
            self.assertEqual(self.evaluate(), first)

        with database() as db:
            changed = CLAUSE.replace("9001", "14001")
            replace_pages(db, "1-2026", [("1-2026", "disciplinare.pdf", 1, changed)])
        self.assertIn("ISO 14001", str(self.evaluate()))

        requirements._CACHE.clear()
        with (
            patch.object(saved_rules, "RULES_VERSION", "newer"),
            patch.object(requirements, "find_requirements", return_value=[]) as read,
        ):
            self.evaluate()
        read.assert_called()

    def test_search_does_not_wait_for_a_writer(self):
        with sqlite3.connect(connection.DB_PATH) as writer:
            writer.execute("BEGIN IMMEDIATE")
            self.assertIn("ISO 9001", str(self.evaluate()))
            writer.rollback()
        writer.close()

    def test_update_saves_only_new_rules(self):
        self.assertEqual(prepare.prepare_rules(), 1)
        self.assertEqual(prepare.prepare_rules(), 0)
        self.add("2-2026", "Testo senza regole")
        self.assertEqual(prepare.prepare_rules(), 1)


class PreparedAnswerTests(MaintenanceCase):
    def test_open_tenders_with_files_are_indexed_once(self):
        self.add("2-2026", "Only the notice", ["ted-notice.txt"])
        self.add("3-2026", "Closed")
        self.add("4-2026", "Broken")
        steps = []
        deadlines = {"3-2026": ["2020-01-01"]}
        with (
            patch.object(prepare, "encoder", return_value=FakeEncoder("Broken")) as model,
            patch.object(prepare, "latest_deadlines", return_value=deadlines),
        ):
            with self.assertLogs(prepare.logger, "ERROR"):
                count = prepare.prepare_answers(lambda *step: steps.append(step))
            self.assertEqual((count, steps), (1, [(1, 2), (2, 2)]))
            self.assertEqual(model.return_value.texts, [CLAUSE])
            model.return_value.fail_on = None
            self.assertEqual(prepare.prepare_answers(), 1)
            self.assertEqual(prepare.prepare_answers(), 0)

    def test_missing_model_is_not_a_failure(self):
        with patch.object(prepare, "encoder", side_effect=ImportError("numpy")), patch("builtins.print"):
            self.assertEqual(prepare.prepare_answers(), 0)


if __name__ == "__main__":
    unittest.main()
