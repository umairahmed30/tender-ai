"""SQLite storage for semantic chunks and their embeddings."""

import hashlib

from tender_ai.ai.setup_ai import REVISION


def ensure_schema(db):
    """Create the chunk tables if they do not exist yet."""
    db.execute(
        """CREATE TABLE IF NOT EXISTS page_chunks (
            tender_id TEXT NOT NULL,
            path TEXT NOT NULL,
            page INTEGER NOT NULL,
            chunk INTEGER NOT NULL,
            text TEXT NOT NULL,
            embedding BLOB NOT NULL,
            model TEXT NOT NULL,
            PRIMARY KEY (tender_id, path, page, chunk))"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS chunk_index (
            tender_id TEXT PRIMARY KEY,
            model TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            chunks INTEGER NOT NULL)"""
    )


def pages_fingerprint(rows):
    """Hash page paths, numbers and text to detect changed content."""
    digest = hashlib.sha256()
    for path, page, text in rows:
        digest.update(f"{path}\x1f{page}\x1f{text}\x1e".encode("utf-8", "replace"))
    return digest.hexdigest()


def is_current(db, tender_id, fingerprint, model=REVISION):
    """Return whether stored chunks match the model and page content."""
    ensure_schema(db)
    row = db.execute(
        "SELECT model, fingerprint FROM chunk_index WHERE tender_id = ?", (tender_id,)
    ).fetchone()
    if not row or row != (model, fingerprint):
        return False
    count = db.execute("SELECT COUNT(*) FROM page_chunks WHERE tender_id = ?", (tender_id,)).fetchone()[0]
    return count > 0


def replace_chunks(db, tender_id, rows, model=REVISION, fingerprint=""):
    """Replace all chunks for one tender and record the index metadata."""
    ensure_schema(db)
    db.execute("DELETE FROM page_chunks WHERE tender_id = ?", (tender_id,))
    db.executemany(
        """INSERT INTO page_chunks
        (tender_id, path, page, chunk, text, embedding, model)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [
            (tender_id, path, page, chunk, text, embedding, model)
            for path, page, chunk, text, embedding in rows
        ],
    )
    db.execute(
        "INSERT OR REPLACE INTO chunk_index (tender_id, model, fingerprint, chunks) VALUES (?, ?, ?, ?)",
        (tender_id, model, fingerprint, len(rows)),
    )
