"""Rank tenders for a company profile and print cited matching signals."""

import argparse
import json
import sys
from pathlib import Path

from tender_ai.database.connection import database
from tender_ai.matching.engine import evaluate_database, summarize
from tender_ai.matching.services import validate_profile

DECISIONS = ("shortlist", "review", "reject", "outside_region", "ineligible", "expired")


def index_documents(db, tender_id=None):
    """Extract and store PDF pages for matching when explicitly requested."""
    from tender_ai.rag.search_pages import index_pages

    query = "SELECT tender_id, local_paths FROM tenders WHERE local_paths IS NOT NULL AND local_paths != '[]'"
    params = ()
    if tender_id:
        query += " AND tender_id = ?"
        params = (tender_id,)
    for tid, raw_paths in db.execute(query, params):
        try:
            paths = [Path(path) for path in json.loads(raw_paths or "[]")]
        except (TypeError, ValueError):
            continue
        pdfs = [path for path in paths if path.suffix.lower() == ".pdf"]
        if not pdfs:
            continue
        print(f"Indexing {tid}: {len(pdfs)} PDFs", file=sys.stderr)
        index_pages(db, tid, pdfs)


def format_evidence(evidence):
    """Render mixed evidence entries as a compact human-readable string."""
    parts = []
    for item in evidence or []:
        if isinstance(item, dict):
            parts.append(item.get("label") or f"{item.get('source', '')}, p. {item.get('page', '')}")
        else:
            parts.append(str(item))
    return "; ".join(parts)


def render_markdown(results, profile, summary, evaluated):
    """Render ranked matching results as Markdown."""
    counts = ", ".join(f"{summary[name]} {name}" for name in DECISIONS if summary.get(name))
    lines = [f"# Tender matches for {profile['name']}", ""]
    lines.append(f"Evaluated {evaluated} notices: {counts or 'none'}.")
    lines.append("")
    if not results:
        lines.append("No notices matched the current filter.")
        return "\n".join(lines) + "\n"
    for index, item in enumerate(results, 1):
        title = " ".join((item["title"] or item["tender_id"] or "").split())
        lines.append(f"## {index}. {item['buyer'] or item['tender_id']} — {title[:120]}")
        lines.append(
            f"- **{item['score']}/100** · **{item['decision']}** · "
            f"deadline {item['deadline'] or 'unknown'} · {item['documents']} saved files"
        )
        for signal in item["signals"]:
            if signal["status"] == "not_applicable":
                continue
            evidence = format_evidence(signal["evidence"])
            suffix = f" Evidence: {evidence}." if evidence else ""
            lines.append(f"- **{signal['name']}** ({signal['status']}): {signal['detail']}{suffix}")
        lines.append("")
    return "\n".join(lines)


def main():
    """CLI: evaluate notices against a profile and print the shortlist."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True, help="Company profile JSON file")
    parser.add_argument("--tender-id", help="Evaluate one notice only")
    parser.add_argument("--today", help="Screening date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--limit", type=int, default=20, help="Maximum results to print (0 = all)")
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--output", type=Path, help="Write the report to a file instead of stdout")
    parser.add_argument(
        "--include-all",
        action="store_true",
        help="Include rejected, expired and ineligible notices in the output",
    )
    parser.add_argument(
        "--index",
        action="store_true",
        help="Extract and store PDF pages before matching (slower, enables turnover checks)",
    )
    args = parser.parse_args()

    try:
        profile = json.loads(args.profile.read_text(encoding="utf-8"))
        validate_profile(profile)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    with database(initialize=True) as db:
        if args.index:
            index_documents(db, args.tender_id)
        results = evaluate_database(db, profile, tender_id=args.tender_id, today=args.today)

    summary = summarize(results)
    shown = (
        results
        if args.include_all
        else [item for item in results if item["decision"] in ("shortlist", "review")]
    )
    if args.limit > 0:
        shown = shown[: args.limit]

    if args.format == "json":
        payload = {
            "profile": profile["name"],
            "evaluated": len(results),
            "shown": len(shown),
            "summary": summary,
            "results": shown,
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    else:
        text = render_markdown(shown, profile, summary, len(results))

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(f"Saved {len(shown)} matches to {args.output}")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
