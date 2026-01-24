"""Searches of the tender list that a person keeps under a name."""

from tender_ai.database.notices import rome_now

MAX_SEARCHES, MAX_NAME, MAX_QUERY = 50, 80, 1000


def create_searches(db):
    db.execute("""CREATE TABLE IF NOT EXISTS saved_searches (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, query TEXT NOT NULL UNIQUE,
        saved_at TEXT NOT NULL)""")


def searches(db):
    create_searches(db)
    rows = db.execute("SELECT id, name, query FROM saved_searches ORDER BY name COLLATE NOCASE, id")
    return [dict(id=number, name=name, query=query) for number, name, query in rows]


def save(db, name, query):
    """Keep a search. The same search under a new name is only renamed."""
    create_searches(db)
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"Give the search a name of 1 to {MAX_NAME} characters.")
    if not query or len(query) > MAX_QUERY:
        raise ValueError("Choose at least one filter before you save a search.")
    known = db.execute("SELECT 1 FROM saved_searches WHERE query=?", (query,)).fetchone()
    if not known and db.execute("SELECT COUNT(*) FROM saved_searches").fetchone()[0] >= MAX_SEARCHES:
        raise ValueError(f"You can save up to {MAX_SEARCHES} searches.")
    db.execute(
        "INSERT INTO saved_searches (name, query, saved_at) VALUES (?, ?, ?) "
        "ON CONFLICT(query) DO UPDATE SET name=excluded.name",
        (name, query, rome_now()),
    )


def delete(db, number):
    create_searches(db)
    return bool(db.execute("DELETE FROM saved_searches WHERE id=?", (number,)).rowcount)
