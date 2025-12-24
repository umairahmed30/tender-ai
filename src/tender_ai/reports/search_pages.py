"""Index a tender's downloaded PDFs and answer simple document questions.

Text is extracted page by page with OCR fallback and stored in the
document_pages table, so later queries do not re-read the PDFs. This is the
rule-based precursor to RAG: exact phrase search, score-table lookup and
English-topic/Italian-clause retrieval via evidence.py.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from tender_ai.database import database
from tender_ai.extraction.document_text import extract_pages
from tender_ai.reports.evidence import TOPICS, passages, topics_for


def normalize(text):
    """Lowercase and collapse whitespace for comparisons."""
    return " ".join(text.casefold().split())


def score_rows(pages, italian):
    """Find scoring lines like "offerta tecnica 70" under a maximum-points heading."""
    evidence = []
    for path, page, text in pages:
        lines = [normalize(line) for line in text.splitlines()]
        for i, line in enumerate(lines):
            match = re.fullmatch(rf"{italian} (\d+(?:[.,]\d+)?)", line)
            # Require a nearby "punteggio massimo" header to avoid unrelated numbers.
            if match and any("punteggio massimo" in header for header in lines[max(0, i - 5) : i]):
                evidence.append((match[1], path, page, line))
    return evidence


def answer_score_question(pages, question):
    """Answer point-scoring questions or fall back to topic retrieval."""
    subjects = {
        "price": ("price offer", "offerta economica"),
        "price offer": ("price offer", "offerta economica"),
        "technical offer": ("technical offer", "offerta tecnica"),
    }
    # Recognize a small set of English phrasings for scoring questions.
    wording = normalize(question).rstrip("?").strip()
    for subject, (english, italian) in subjects.items():
        if wording in {
            f"how many points is the {subject} worth",
            f"how many points is {subject} worth",
            f"how much is {subject} worth",
            f"how many points for {subject}",
            f"what is the {subject} weighting",
        }:
            break
    else:
        # Not a scoring question: look for a known procurement topic instead.
        topics = topics_for(question)
        if not topics:
            print("Ask about scoring or one of these topics: " + ", ".join(TOPICS))
            return
        pages = list(pages)
        for topic in topics:
            print(topic)
            results = passages(pages, topic)
            if not results:
                print("No matching passage found in these PDFs.")
            for path, page, excerpt in results:
                print(f"{path}, page {page}: {excerpt}\n")
        return

    # Scoring question: report all matching tables and flag contradictions.
    evidence = score_rows(pages, italian)
    if not evidence:
        print(f"No matching {english} score table found in this tender's PDFs.")
        return
    if len({score for score, *_ in evidence}) > 1:
        print(f"The PDFs give different {english} scores. Check the cited tables.")
    else:
        print(f"The {english} is worth up to {evidence[0][0]} points.")
    for _, path, page, line in evidence:
        print(f"{path}, page {page}: {line}")


def index_pages(db, tender_id, pdfs):
    """Extract page text from a tender's PDFs into document_pages.

    The whole tender is re-indexed on each call, so renamed/replaced PDFs do
    not leave stale rows behind.
    """
    db.execute("""CREATE TABLE IF NOT EXISTS document_pages (
        tender_id TEXT, path TEXT, page INTEGER, text TEXT,
        PRIMARY KEY (tender_id, path, page))""")
    rows = []
    for pdf in pdfs:
        for page in extract_pages(pdf):
            if page.review:
                print(f"{pdf}, page {page.number} — {page.review}", file=sys.stderr)
            rows.append((tender_id, str(pdf), page.number, page.text))
    db.execute("DELETE FROM document_pages WHERE tender_id = ?", (tender_id,))
    db.executemany("INSERT INTO document_pages VALUES (?, ?, ?, ?)", rows)


def main():
    """CLI: index one tender, then search or answer a question."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tender_id")
    parser.add_argument(
        "--ask",
        action="store_true",
        help="Ask about scoring or find Italian evidence for an English procurement topic",
    )
    parser.add_argument("phrase", help="Words to find in the document's language")
    args = parser.parse_args()
    phrase = normalize(args.phrase)
    if not phrase:
        parser.error("Enter a search phrase.")

    with database() as db:
        row = db.execute("SELECT local_paths FROM tenders WHERE tender_id = ?", (args.tender_id,)).fetchone()
        if not row:
            parser.error("Unknown tender ID.")
        pdfs = [Path(p) for p in json.loads(row[0] or "[]") if Path(p).suffix.lower() == ".pdf"]
        if not pdfs:
            parser.error("This tender has no downloaded PDFs.")

        # Always re-index so the latest files are searchable.
        index_pages(db, args.tender_id, pdfs)
        found = False
        pages = db.execute(
            "SELECT path, page, text FROM document_pages WHERE tender_id = ? ORDER BY path, page",
            (args.tender_id,),
        )

        # --ask: answer a question; otherwise do an exact phrase search.
        if args.ask:
            answer_score_question(pages, args.phrase)
            return
        for path, page, text in pages:
            for line in text.splitlines():
                if phrase in normalize(line):
                    print(f"{Path(path).name}, page {page}: {' '.join(line.split())}")
                    found = True
        if not found:
            print("No matching line found.")


if __name__ == "__main__":
    main()
