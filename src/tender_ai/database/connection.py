"""SQLite connection lifecycle and the shared tenders schema."""

import sqlite3
from contextlib import contextmanager

from tender_ai.core.config import DB_PATH


def connect(*, read_only=False) -> sqlite3.Connection:
    """Open a connection owned by the caller. Readers never create an empty database."""
    if read_only:
        return sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH)


def init_db() -> sqlite3.Connection:
    """Open the database and create/migrate the tenders table."""
    conn = connect()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tenders (
            tender_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            publication_date TEXT,
            title TEXT,
            buyer TEXT,
            doc_urls TEXT,
            local_paths TEXT,
            download_status TEXT DEFAULT 'pending',
            raw_path TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS collection_results (
            batch_id TEXT,
            tender_id TEXT,
            result TEXT,
            PRIMARY KEY(batch_id, tender_id)
        )
    """)
    # Lightweight migration: add notice_type to databases created by older runs.
    if "notice_type" not in {row[1] for row in conn.execute("PRAGMA table_info(tenders)")}:
        conn.execute("ALTER TABLE tenders ADD COLUMN notice_type TEXT")
    conn.commit()
    return conn


@contextmanager
def database(*, read_only=False, initialize=False):
    """Commit successful work, roll back exceptions and always release the connection."""
    conn = init_db() if initialize else connect(read_only=read_only)
    try:
        with conn:
            yield conn
    finally:
        conn.close()
