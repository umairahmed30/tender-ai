"""Embed tender pages with the local multilingual model and retrieve passages.

Each page is split into overlapping word chunks and embedded once into SQLite.
Retrieval ranks pages with a hybrid score: the best chunk's semantic cosine
similarity from the multilingual encoder, plus a small lexical bonus from
topic-expanded Italian phrases, plus a bonus when the page contains the kind
of value the question asks for (for example a date for a deadline question).
The matching chunk and full page text are returned with page-level citations.
"""

import logging
import re
import sys
from array import array
from pathlib import Path

from tender_ai.ai.setup_ai import REVISION
from tender_ai.database.chunks import ensure_schema, is_current, pages_fingerprint, replace_chunks
from tender_ai.rag.chunking import chunk_pages
from tender_ai.rag.query import anchor_match, expand_question, lexical_score

logger = logging.getLogger(__name__)
BATCH_SIZE = 24
DEFAULT_LEXICAL_WEIGHT = 0.35
DEFAULT_HINT_BONUS = 0.35
SUBJECT_ANCHOR_BONUS = 0.4


def vector_to_blob(vector):
    """Store a float vector as little-endian float32 bytes for SQLite."""
    values = array("f", (float(value) for value in vector))
    if sys.byteorder != "little":
        values.byteswap()
    return values.tobytes()


def blob_to_vector(blob):
    """Decode a stored little-endian float32 embedding into an array."""
    values = array("f")
    values.frombytes(blob)
    if sys.byteorder != "little":
        values.byteswap()
    return values


def dot_product(left, right):
    """Return the dot product of two equally sized float sequences."""
    return sum(float(a) * float(b) for a, b in zip(left, right))


def model_version(encoder):
    """Return the encoder version string used to invalidate stored chunks."""
    return getattr(encoder, "model_id", REVISION)


def load_pages(db, tender_id):
    """Return cached document pages for one tender, or an empty list."""
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "document_pages" not in tables:
        return []
    return list(
        db.execute(
            "SELECT path, page, text FROM document_pages WHERE tender_id = ? ORDER BY path, page",
            (tender_id,),
        )
    )


def build_index(db, tender_id, encoder, *, refresh=False):
    """Create or reuse chunk embeddings for one tender.

    Returns the number of stored chunks. Existing rows are reused when the
    model version and page fingerprint are unchanged.
    """
    pages = load_pages(db, tender_id)
    model = model_version(encoder)
    fingerprint = pages_fingerprint(pages)
    ensure_schema(db)
    if not refresh and is_current(db, tender_id, fingerprint, model):
        return db.execute("SELECT chunks FROM chunk_index WHERE tender_id = ?", (tender_id,)).fetchone()[0]

    rows = chunk_pages(pages)
    stored = []
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        vectors = encoder.encode([row[3] for row in batch])
        for row, vector in zip(batch, vectors):
            stored.append((row[0], row[1], row[2], row[3], vector_to_blob(vector)))
    replace_chunks(db, tender_id, stored, model=model, fingerprint=fingerprint)
    return len(stored)


def page_texts(db, tender_id=None):
    """Load full page text keyed by ``(tender_id, path, page)``."""
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "document_pages" not in tables:
        return {}
    query = "SELECT tender_id, path, page, text FROM document_pages"
    params = ()
    if tender_id:
        query += " WHERE tender_id = ?"
        params = (tender_id,)
    return {(tid, path, page): text for tid, path, page, text in db.execute(query, params)}


def search(
    db,
    question,
    encoder,
    *,
    tender_id=None,
    top_k=5,
    lexical_weight=DEFAULT_LEXICAL_WEIGHT,
    hint_bonus=DEFAULT_HINT_BONUS,
):
    """Return page passages ranked by hybrid semantic and lexical relevance."""
    ensure_schema(db)
    query = """SELECT tender_id, path, page, chunk, text, embedding
               FROM page_chunks"""
    params = ()
    if tender_id:
        query += " WHERE tender_id = ?"
        params = (tender_id,)
    rows = list(db.execute(query, params))
    if not rows:
        return []

    expansion = expand_question(question)
    terms, hint = expansion.terms, expansion.hint
    query_vector = encoder.encode([question])[0]
    pages = page_texts(db, tender_id)

    # Keep the strongest chunk embedding for each page.
    best_chunks = {}
    for row in rows:
        key = (row[0], row[1], row[2])
        vector = blob_to_vector(row[5])
        cosine = dot_product(vector, query_vector)
        current = best_chunks.get(key)
        if current is None or cosine > current["semantic_score"]:
            best_chunks[key] = {
                "semantic_score": cosine,
                "chunk": row[3],
                "chunk_text": row[4],
            }

    hits = []
    for (tid, path, page), best in best_chunks.items():
        text = pages.get((tid, path, page)) or best["chunk_text"]
        lexical = lexical_score(text, terms)
        has_hint = bool(hint and re.search(hint, text, re.I))
        anchored = expansion.topic == "subject" and anchor_match(text, expansion.anchor)
        score = (
            best["semantic_score"]
            + lexical_weight * lexical
            + (hint_bonus if has_hint else 0.0)
            + (SUBJECT_ANCHOR_BONUS if anchored else 0.0)
        )
        hits.append(
            {
                "tender_id": tid,
                "source": path,
                "page": page,
                "chunk": best["chunk"],
                "text": text,
                "semantic_score": round(best["semantic_score"], 4),
                "lexical_score": round(lexical, 4),
                "has_hint": has_hint,
                "anchored": anchored,
                "score": round(score, 4),
                "label": f"{Path(path).name}, p. {page}",
            }
        )

    hits.sort(key=lambda hit: (-hit["score"], -hit["semantic_score"], hit["source"], hit["page"]))
    return hits[:top_k]
