"""SQLite connection lifecycle and the shared tenders schema."""

import sqlite3
from contextlib import contextmanager

from tender_ai.core.config import DB_PATH

# How long to wait for another program that is writing.
WAIT = 30


def connect(*, read_only=False, check_same_thread=True) -> sqlite3.Connection:
    """Open a connection owned by the caller. Readers never create an empty database.

    Long-running servers can disable SQLite's thread check when a request
    connection crosses thread-pool workers while still using it sequentially.
    """
    if read_only:
        return sqlite3.connect(
            DB_PATH.resolve().as_uri() + "?mode=ro",
            uri=True,
            check_same_thread=check_same_thread,
            timeout=WAIT,
        )
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH, check_same_thread=check_same_thread, timeout=WAIT)


def _read_while_writing(conn):
    """Turn on SQLite's write-ahead log, so pages open normally during an update.

    The setting is stored in the database file. It can only change while nobody
    else is using the database, so otherwise the next connection tries again.
    """
    if conn.execute("PRAGMA journal_mode").fetchone()[0] in ("wal", "memory"):
        return
    try:
        conn.execute("PRAGMA busy_timeout=0")
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    finally:
        conn.execute(f"PRAGMA busy_timeout={WAIT * 1000}")


def init_db(*, check_same_thread=True) -> sqlite3.Connection:
    """Open the database and create/migrate the tenders table."""
    conn = connect(check_same_thread=check_same_thread)
    try:
        _read_while_writing(conn)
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
        # The Italian code (CIG) of each lot. It names a tender exactly on every website.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tender_codes (
                tender_id TEXT,
                cig TEXT,
                PRIMARY KEY(tender_id, cig)
            )
        """)
        # Lightweight migrations for databases created by older runs.
        columns = {row[1] for row in conn.execute("PRAGMA table_info(tenders)")}
        for name, definition in (
            ("notice_type", "TEXT"),
            ("cpv_codes", "TEXT"),
            ("place_of_performance", "TEXT"),
        ):
            if name not in columns:
                conn.execute(f"ALTER TABLE tenders ADD COLUMN {name} {definition}")
        conn.commit()
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def database(*, read_only=False, initialize=False, check_same_thread=True):
    """Commit successful work, roll back exceptions and always release the connection."""
    conn = None
    try:
        conn = (
            init_db(check_same_thread=check_same_thread)
            if initialize
            else connect(read_only=read_only, check_same_thread=check_same_thread)
        )
        with conn:
            yield conn
    finally:
        if conn is not None:
            conn.close()
