"""Extract saved document pages and build chunk embeddings in one batch.

Reuses the same page fingerprint and model checks as ``ask``, so unchanged
tenders are skipped quickly. Per-tender extraction failures are reported and
do not stop the rest of the batch.
"""

import argparse
import json
import sys
from pathlib import Path

from tender_ai.database.connection import database
from tender_ai.document_processing.document_text import ERRORS, SUPPORTED
from tender_ai.rag.ask import ensure_pages
from tender_ai.rag.semantic_search import build_index, load_pages

DOCUMENT_SUFFIXES = SUPPORTED - {".zip"}


def saved_pdfs(local_paths):
    """Backward-compatible alias: return only PDF paths."""
    try:
        paths = [Path(path) for path in json.loads(local_paths or "[]")]
    except (TypeError, ValueError):
        return []
    return [path for path in paths if path.suffix.lower() == ".pdf"]


def saved_documents(local_paths):
    """Return the saved document paths for a tender row.

    Indexing is no longer limited to PDFs: Office, XML and image files are
    also extractable, so including them keeps more notices searchable.
    """
    try:
        paths = [Path(path) for path in json.loads(local_paths or "[]")]
    except (TypeError, ValueError):
        return []
    return [path for path in paths if path.suffix.lower() in DOCUMENT_SUFFIXES]


def index_saved_documents(db, local_encoder=None, *, tender_id=None, limit=None, refresh=False):
    """Index saved tender documents and optionally build chunk embeddings.

    Returns one result dictionary per eligible tender. When ``local_encoder``
    is ``None`` only page text is extracted. Raises ``ValueError`` for an
    invalid limit and lets database errors propagate.
    """
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    query = "SELECT tender_id, local_paths FROM tenders WHERE local_paths IS NOT NULL AND local_paths != '[]'"
    params = ()
    if tender_id:
        query += " AND tender_id = ?"
        params = (tender_id,)
    query += " ORDER BY publication_date DESC, tender_id"

    results = []
    processed = 0
    for tid, raw_paths in db.execute(query, params):
        docs = saved_documents(raw_paths)
        if not docs:
            continue
        if limit is not None and processed >= limit:
            break
        processed += 1
        try:
            ensure_pages(db, tid, raw_paths, refresh=refresh)
            pages = len(load_pages(db, tid))
            chunks = None
            if local_encoder is not None:
                chunks = build_index(db, tid, local_encoder, refresh=refresh)
            results.append({"tender_id": tid, "status": "indexed", "pages": pages, "chunks": chunks})
        except ERRORS as exc:
            results.append({"tender_id": tid, "status": "error", "error": str(exc)})
        finally:
            # Persist each tender so long batches stay resumable and release SQLite's write lock.
            db.commit()
    return results


def main():
    """CLI: index saved documents and chunk embeddings for one or more tenders."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tender-id", help="Index one notice only")
    parser.add_argument("--limit", type=int, help="Process at most this many tenders with documents")
    parser.add_argument("--refresh", action="store_true", help="Re-extract pages and rebuild embeddings")
    parser.add_argument(
        "--extract-only",
        action="store_true",
        help="Extract document pages without loading the AI model or building embeddings",
    )
    parser.add_argument("--json", action="store_true", help="Print the full JSON result")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive.")

    local_encoder = None
    if not args.extract_only:
        from tender_ai.ai.semantic import encoder

        try:
            local_encoder = encoder()
        except (ImportError, FileNotFoundError, OSError, RuntimeError) as exc:
            parser.exit(
                1,
                f"Local AI model unavailable ({exc}). Run `src/tender.py setup-ai` or pass --extract-only.\n",
            )

    with database(initialize=True) as db:
        results = index_saved_documents(
            db,
            local_encoder,
            tender_id=args.tender_id,
            limit=args.limit,
            refresh=args.refresh,
        )

    errors = [item for item in results if item["status"] == "error"]
    if args.json:
        payload = {
            "processed": len(results),
            "errors": len(errors),
            "results": results,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    for item in results:
        if item["status"] == "error":
            print(f"{item['tender_id']}: error — {item['error']}", file=sys.stderr)
        elif item["chunks"] is None:
            print(f"{item['tender_id']}: {item['pages']} pages (pages only)")
        else:
            print(f"{item['tender_id']}: {item['pages']} pages, {item['chunks']} chunks")
    print(
        f"Processed {len(results)} tenders, {len(errors)} errors.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
