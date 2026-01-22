"""Transactional watch memory and the human review queue."""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

LEDGER = "watch.sqlite3"
SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    notice TEXT NOT NULL,
    run_id TEXT NOT NULL,
    evidence TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reason TEXT NOT NULL,
    resolved_note TEXT,
    PRIMARY KEY (notice, run_id)
);
"""


@contextmanager
def transaction(folder):
    folder.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(folder / LEDGER, timeout=1)) as db:
        db.execute(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        with db:
            yield db


def snapshot(row):
    """Compare only evidence actually used by the scout and reviewer."""
    return json.dumps(row, ensure_ascii=False, sort_keys=True)


def changed(db, notice, row):
    latest = db.execute(
        "SELECT evidence FROM reviews WHERE notice=? ORDER BY rowid DESC LIMIT 1", (notice,)
    ).fetchone()
    return latest is None or latest[0] != snapshot(row)


def save(db, run_id, rows, result, reason):
    selected = result.get("notice")
    for notice, row in rows.items():
        if notice != selected and result["outcome"] != "no_relevant_notice":
            continue
        db.execute(
            "INSERT INTO reviews (notice, run_id, evidence, outcome, reason) VALUES (?, ?, ?, ?, ?)",
            (notice, run_id, snapshot(row), result["outcome"], reason),
        )


LATEST = """SELECT max(rowid) FROM reviews GROUP BY notice"""


def review_queue(folder, limit=20):
    path = Path(folder) / LEDGER
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            f"""SELECT notice, run_id, evidence, outcome, reason FROM reviews
            WHERE rowid IN ({LATEST}) AND resolved_note IS NULL AND outcome != 'no_relevant_notice'
            ORDER BY rowid LIMIT ?""",
            (limit,),
        )
        items = []
        for row in rows:
            evidence = json.loads(row["evidence"])
            items.append(
                {
                    "notice": row["notice"],
                    "run_id": row["run_id"],
                    "title": evidence["title"],
                    "source": f"https://ted.europa.eu/en/notice/-/detail/{row['notice']}",
                    "lot_dates": evidence["lot_dates"],
                    "outcome": row["outcome"],
                    "reason": row["reason"],
                }
            )
        return items


def resolve(folder, notice, run_id, note):
    if not note.strip():
        raise ValueError("A review note is required")
    with transaction(folder) as db:
        updated = db.execute(
            f"""UPDATE reviews SET resolved_note=? WHERE notice=? AND run_id=?
            AND rowid IN ({LATEST}) AND resolved_note IS NULL AND outcome != 'no_relevant_notice'""",
            (note.strip(), notice, run_id),
        )
        if updated.rowcount != 1:
            raise ValueError("The specified review is missing, closed or superseded")
