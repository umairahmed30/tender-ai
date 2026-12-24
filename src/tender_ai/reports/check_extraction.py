"""Compare submission dates in saved PDF text with saved TED dates. Optionally recheck missing dates across all saved files."""

import argparse
import json

from tender_ai.core.config import EXTRACTIONS_DIR
from tender_ai.database.connection import database
from tender_ai.document_processing.document_text import ERRORS, Page, run
from tender_ai.extraction.deadlines import deadline_hint, deadline_summary
from tender_ai.extraction.extract import FIELDS, ai_suggestions, candidates, extract, tender_files


def compare(values, expected):
    """Compare the full set of document dates with the notice dates."""
    dates = {v[:10] for v in values}
    if not dates:
        return "missing"
    return "match" if dates == expected else "review"


def check(tender_id, inspect_missing=False):
    """Check one tender for missing or conflicting submission deadlines."""
    paths, dates = tender_files(tender_id)
    pdfs = [p for p in paths if p.suffix.lower() == ".pdf"]
    if not dates or not pdfs:
        return None
    fields = {key: [] for key in FIELDS}
    documents, skipped = [], []
    for pdf in pdfs:
        try:
            raw = run(["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), "-"])
        except ERRORS:
            skipped.append(str(pdf))
            continue
        pages = []
        for n, text in enumerate(raw.decode(errors="replace").split("\f"), 1):
            if not text.strip():
                continue
            page = Page(n, text, "text")
            pages.append(vars(page))
            for key, value, evidence in candidates(page):
                if key == "deadline" or not fields[key]:
                    fields[key].append(
                        dict(value=value, source=str(pdf), page=n, evidence=evidence, extractor="rules")
                    )
        if pages:
            documents.append(dict(path=str(pdf), pages=pages))
        else:
            skipped.append(str(pdf))

    def result():
        return compare([x["value"] for x in fields["deadline"]], set(dates))

    before = result()
    ai_suggestions(documents, fields)
    summary = deadline_summary(fields["deadline"], dates, documents)
    inspection = None
    if inspect_missing and not fields["deadline"]:
        print(f"Reading all {len(paths)} files for {tender_id}", flush=True)
        full = extract(paths, dates, ai=True)
        pages = [page for doc in full["documents"] for page in doc["pages"]]
        summary = full["deadline_summary"]
        inspection = dict(
            files=len(paths),
            read=len(full["documents"]),
            pages=len(pages),
            ocr_pages=sum(p["method"].endswith("ocr") for p in pages),
            warnings=[
                w
                for w in full["warnings"]
                if "could not be read" in w or " p. " in w or "AI unavailable" in w
            ],
            matches=full["fields"]["deadline"],
        )
    return dict(
        tender=tender_id,
        ted=dates,
        rules=before,
        combined=result(),
        deadlines=fields["deadline"],
        deadline_summary=summary,
        inspection=inspection,
        suggestions={k: [x for x in rows if x["extractor"] == "semantic"] for k, rows in fields.items()},
        skipped_pdfs=skipped,
        text_pages=sum(len(d["pages"]) for d in documents),
    )


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inspect-missing", action="store_true", help="Retry missing dates with Office files and OCR"
    )
    args = parser.parse_args()
    with database(read_only=True) as db:
        ids = db.execute("SELECT tender_id FROM tenders WHERE local_paths != '[]' ORDER BY tender_id")
        rows = [row for (tid,) in ids if (row := check(tid, args.inspect_missing))]
    output = EXTRACTIONS_DIR / "date_check.json"
    if args.inspect_missing:
        output = output.with_name("deadline_audit.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    print(f"Compared {len(rows)} tenders with saved TED dates. Text PDFs only. No manual accuracy score.")
    for method in ("rules", "combined"):
        print(
            method,
            {status: sum(r[method] == status for r in rows) for status in ("match", "review", "missing")},
        )
    if args.inspect_missing:
        for row in rows:
            if row["inspection"]:
                summary = row["deadline_summary"]
                reason = (
                    deadline_hint(summary)
                    if not summary["document_values"]
                    else str(summary["document_values"])
                )
                print(row["tender"], summary["status"], reason)
    print(output)


if __name__ == "__main__":
    main()
