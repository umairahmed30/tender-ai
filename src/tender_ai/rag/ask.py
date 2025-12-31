"""Ask a natural-language question about a tender's saved documents."""

import argparse
import hashlib
import json
from pathlib import Path

from tender_ai.ai.semantic import encoder
from tender_ai.database.connection import database
from tender_ai.rag.answer import answer_question
from tender_ai.rag.search_pages import index_pages
from tender_ai.rag.semantic_search import build_index, load_pages


def ensure_pages(db, tender_id, local_paths, refresh=False):
    """Extract pages when the source PDF set or its contents change."""
    try:
        paths = [Path(path) for path in json.loads(local_paths or "[]")]
    except (TypeError, ValueError) as exc:
        raise ValueError("Stored document paths are not valid JSON.") from exc
    pdfs = [path for path in paths if path.suffix.lower() == ".pdf"]
    if not pdfs:
        raise ValueError("This tender has no downloaded PDFs.")
    digest = hashlib.sha256()
    try:
        for path in sorted(pdfs):
            digest.update(str(path).encode())
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
    except OSError as exc:
        raise ValueError(f"Cannot read a saved PDF: {exc}") from exc
    fingerprint = digest.hexdigest()
    db.execute("""CREATE TABLE IF NOT EXISTS page_source_index (
        tender_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)""")
    indexed = db.execute(
        "SELECT fingerprint FROM page_source_index WHERE tender_id = ?", (tender_id,)
    ).fetchone()
    if not refresh and indexed == (fingerprint,) and load_pages(db, tender_id):
        return
    index_pages(db, tender_id, pdfs)
    db.execute(
        "INSERT OR REPLACE INTO page_source_index (tender_id, fingerprint) VALUES (?, ?)",
        (tender_id, fingerprint),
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
        parser.exit(1, f"Local AI model unavailable ({exc}). Run `src/tender.py setup-ai`.\n")

    with database(initialize=True) as db:
        row = db.execute("SELECT local_paths FROM tenders WHERE tender_id = ?", (args.tender_id,)).fetchone()
        if not row:
            parser.error("Unknown tender ID.")
        try:
            ensure_pages(db, args.tender_id, row[0], refresh=args.refresh)
        except ValueError as exc:
            parser.error(str(exc))
        build_index(db, args.tender_id, local_encoder, refresh=args.refresh)
        result = answer_question(
            db,
            question,
            local_encoder,
            tender_id=args.tender_id,
            top_k=args.top,
            min_score=args.min_score,
            use_llm=args.llm,
        )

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


if __name__ == "__main__":
    main()
