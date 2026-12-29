"""SQLite storage for the searchable page index."""


def create_pages(db):
    db.execute("""CREATE TABLE IF NOT EXISTS document_pages (
        tender_id TEXT, path TEXT, page INTEGER, text TEXT,
        PRIMARY KEY (tender_id, path, page))""")


def read_pages(db, tender_id):
    """Return the saved (path, page, text) rows of one tender, in reading order."""
    return db.execute(
        "SELECT path, page, text FROM document_pages WHERE tender_id = ? ORDER BY path, page", (tender_id,)
    ).fetchall()


def replace_pages(db, tender_id, rows):
    create_pages(db)
    db.execute("DELETE FROM document_pages WHERE tender_id = ?", (tender_id,))
    db.executemany("INSERT INTO document_pages VALUES (?, ?, ?, ?)", rows)
