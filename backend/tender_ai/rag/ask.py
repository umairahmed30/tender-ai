"""Ask a natural-language question about a tender's saved documents."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from tender_ai.ai.semantic import encoder
from tender_ai.database.connection import database
from tender_ai.database.pages import replace_pages
from tender_ai.documents.document_text import SUPPORTED, extract_pages
from tender_ai.rag.answer import answer_question
from tender_ai.rag.semantic_search import build_index, load_pages


def files_fingerprint(docs):
    """Hash file names and contents, to notice added, replaced or removed files."""
    digest = hashlib.sha256()
    try:
        for path in sorted(docs):
            digest.update(str(path).encode())
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
    except OSError as exc:
        raise ValueError(f"Cannot read a saved PDF or supported document: {exc}") from exc
    return digest.hexdigest()


def create_source_index(db):
    db.execute("""CREATE TABLE IF NOT EXISTS page_source_index (
        tender_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)""")


def index_pages(db, tender_id, docs):
    """Read the documents of a tender again and replace its saved pages."""
    rows = []
    for path in docs:
        for page in extract_pages(path):
            if page.review:
                print(f"{path}, page {page.number} — {page.review}", file=sys.stderr)
            rows.append((tender_id, str(path), page.number, page.text))
    replace_pages(db, tender_id, rows)


def ensure_pages(db, tender_id, local_paths, refresh=False):
    """Extract pages when the source document set or its contents change."""
    try:
        paths = [Path(path) for path in json.loads(local_paths or "[]")]
    except (TypeError, ValueError) as exc:
        raise ValueError("Stored document paths are not valid JSON.") from exc
    docs = [path for path in paths if path.suffix.lower() in SUPPORTED]
    if not docs:
        raise ValueError("This tender has no downloaded PDFs or supported documents.")
    fingerprint = files_fingerprint(docs)
    create_source_index(db)
    indexed = db.execute(
        "SELECT fingerprint FROM page_source_index WHERE tender_id = ?", (tender_id,)
    ).fetchone()
    if not refresh and indexed == (fingerprint,) and load_pages(db, tender_id):
        return
    index_pages(db, tender_id, docs)
    db.execute(
        "INSERT OR REPLACE INTO page_source_index (tender_id, fingerprint) VALUES (?, ?)",
        (tender_id, fingerprint),
    )


def answer_tender(
    db,
    tender_id,
    question,
    local_encoder,
    *,
    top_k=10,
    min_score=0.25,
    use_llm=False,
    refresh=False,
):
    """Ensure pages are extracted, index chunks and answer one cited question.

    Raises ``LookupError`` for an unknown tender and ``ValueError`` when the
    tender has no readable supported documents.
    """
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id = ?", (tender_id,)).fetchone()
    if not row:
        raise LookupError("Unknown tender ID.")
    ensure_pages(db, tender_id, row[0], refresh=refresh)
    db.commit()  # Indexing can take a while and must not keep others from writing.
    build_index(db, tender_id, local_encoder, refresh=refresh)
    return answer_question(
        db,
        question,
        local_encoder,
        tender_id=tender_id,
        top_k=top_k,
        min_score=min_score,
        use_llm=use_llm,
    )


def main():
    """CLI: retrieve passages and answer with page citations."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tender_id", help="Notice ID whose local documents should be searched")
    parser.add_argument("question", nargs="+", help="Question in English or Italian")
    parser.add_argument("--top", type=int, default=10, help="Passages to retrieve")
    parser.add_argument("--min-score", type=float, default=0.25, help="Minimum similarity for an answer")
    parser.add_argument("--json", action="store_true", help="Print the full JSON result")
    parser.add_argument("--llm", action="store_true", help="Use an optional OpenAI-compatible endpoint")
    parser.add_argument("--refresh", action="store_true", help="Re-extract pages and rebuild embeddings")
    args = parser.parse_args()
    question = " ".join(args.question).strip()
    if not question:
        parser.error("Enter a question.")

    try:
        local_encoder = encoder()
    except (ImportError, FileNotFoundError, OSError, RuntimeError) as exc:
        parser.exit(1, f"Local AI model unavailable ({exc}). Run `tender.py setup-ai`.\n")

    with database(initialize=True) as db:
        try:
            result = answer_tender(
                db,
                args.tender_id,
                question,
                local_encoder,
                top_k=args.top,
                min_score=args.min_score,
                use_llm=args.llm,
                refresh=args.refresh,
            )
        except (LookupError, ValueError) as exc:
            parser.error(str(exc))

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(result["answer"])
    if result["low_confidence"]:
        print("\nLow confidence: the best passage was below the similarity threshold.")
    print(f"\nMode: {result['mode']} · top similarity: {result['top_score']}")
    if result["citations"]:
        print("\nCitations:")
        for citation in result["citations"]:
            print(f"- {citation['label']} (similarity {citation['score']:.3f})")
    print("\nPassages:")
    for hit in result["passages"]:
        print(f"\n{hit['label']} — similarity {hit['score']:.3f}")
        print(" ".join(hit["text"].split()))
