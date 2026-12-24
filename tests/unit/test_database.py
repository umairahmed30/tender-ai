"""Tests for the SQLite connection context manager."""

import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.database.connection import init_db


class DatabaseLifecycleTests(unittest.TestCase):
    def test_init_db_closes_connection_when_setup_fails(self):
        conn = MagicMock()
        conn.execute.side_effect = sqlite3.OperationalError("database is locked")
        with patch("tender_ai.database.connection.connect", return_value=conn):
            with self.assertRaises(sqlite3.OperationalError):
                init_db()
        conn.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
