"""SQLite storage for the searchable page index."""


def replace_pages(db, tender_id, rows):
    db.execute("""CREATE TABLE IF NOT EXISTS document_pages (
        tender_id TEXT, path TEXT, page INTEGER, text TEXT,
        PRIMARY KEY (tender_id, path, page))""")
    db.execute("DELETE FROM document_pages WHERE tender_id = ?", (tender_id,))
    db.executemany("INSERT INTO document_pages VALUES (?, ?, ?, ?)", rows)
