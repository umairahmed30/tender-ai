"""Build a local HTML briefing for tenders with downloaded PDFs.

The briefing is the current end-to-end prototype: it indexes each tender's
PDFs, extracts scoring and turnover requirements, checks them against a
company profile, and links every claim back to a PDF page. It also renders a
keyword-based shortlist of tenders that match the profile's services.
"""

import argparse
import json
import os
from functools import lru_cache
from html import escape, unescape
from pathlib import Path
from urllib.parse import quote

from tender_ai.core.config import DATA_DIR, DOCS_DIR
from tender_ai.database.connection import database
from tender_ai.matching.engine import evaluate_database, summarize
from tender_ai.matching.turnover import best_three, parse_requirement
from tender_ai.rag.evidence import TOPICS, passages
from tender_ai.rag.search_pages import index_pages, score_rows


@lru_cache(maxsize=8)
def raw_notices(path):
    """Load a raw TED run file once and index its notices by publication number."""
    return {n["publication-number"]: n for n in json.loads(Path(path).read_text())["notices"]}


def citation(path, page, output):
    """Render a clickable page citation relative to the HTML output file."""
    relative = quote(os.path.relpath(path, output.parent))
    return f'<a href="{relative}#page={page}">{escape(Path(path).name)}, p. {page}</a>'


def turnover_check(pages, profile, publication_date, output):
    """Compare a tender's turnover minimum with the company profile.

    Deliberately narrow: only clauses stating the "best three of the last five
    years" rule and a euro amount are interpreted. Anything else is flagged
    for manual review instead of guessing.
    """
    requirement = parse_requirement(pages)
    if requirement["status"] == "unknown":
        return "<p>Manual review needed: no unambiguous euro minimum with a supported calculation period.</p>"
    if requirement["status"] == "conflict":
        amounts = ", ".join(sorted({f"€{clause['minimum']:,.2f}" for clause in requirement["clauses"]}))
        return f"<p>Manual review needed: conflicting turnover minimums ({escape(amounts)}).</p>"

    clause = requirement["clause"]
    minimum = requirement["minimum"]
    source = citation(clause["source"], clause["page"], output)
    detail = f"<p>Minimum €{minimum:,.2f} excluding VAT, across the best three of the five preceding years. {source}</p>"
    # The rule uses the five years before publication; all five must exist.
    try:
        year = int(publication_date[:4])
        history = profile["annual_turnover_eur_ex_vat"]
        best = best_three(history, year)
    except (KeyError, TypeError, ValueError):
        return (
            detail
            + "<p>Insufficient data. Supply turnover excluding VAT for all five preceding years and a publication year.</p>"
        )

    total = sum(amount for amount, _ in best)
    result = "Meets" if total >= minimum else "Falls below"
    breakdown = " + ".join(f"€{amount:,.2f} ({y})" for amount, y in best)
    return detail + (
        f"<p><b>{result} this turnover minimum</b> based on the profile figures."
        f"<br>{breakdown} = €{total:,.2f}.</p>"
    )


def briefing(db, row, output, profile=None):
    """Render one tender card as HTML, or "" when it has no usable files."""
    tender, title, buyer, raw, paths = row
    pdfs = [Path(p) for p in json.loads(paths or "[]") if Path(p).suffix.lower() == ".pdf"]
    inventories = sorted((DOCS_DIR / tender).glob("attachments-*.json"))
    if not pdfs and not inventories:
        return ""

    # Index page text first so scoring/evidence functions can query it.
    index_pages(db, tender, pdfs)
    pages = list(
        db.execute(
            "SELECT path,page,text FROM document_pages WHERE tender_id=? ORDER BY path,page", (tender,)
        )
    )

    # Notice metadata (deadline/title) comes from the saved raw TED response.
    notice = raw_notices(raw).get(tender, {}) if raw and Path(raw).is_file() else {}
    dates = notice.get("deadline-receipt-tender-date-lot") or []
    if isinstance(dates, str):
        dates = [dates]
    deadline = ", ".join(dict.fromkeys(str(d)[:10] for d in dates)) or "Unavailable in the saved notice"
    parts = [
        f"<article><h2>{escape(buyer or tender)}</h2><p>{escape(unescape(title or ''))}</p>",
        f"<p><b>Bid deadline (TED)</b> &nbsp; {escape(deadline)} · "
        f'<a href="https://ted.europa.eu/en/notice/-/detail/{quote(tender)}">Notice {escape(tender)}</a></p>',
        "<h3>Maximum points</h3><ul>",
    ]
    # Scoring tables: extract the maximum points for technical and price offers.
    for label, italian in [("Technical offer", "offerta tecnica"), ("Price", "offerta economica")]:
        rows = score_rows(pages, italian)
        scores = [f"{escape(score)} points · {citation(path, page, output)}" for score, path, page, _ in rows]
        parts.append(f"<li>{label}: " + (" / ".join(scores) or "No matching table found") + "</li>")
    parts.append("</ul>")

    # Optional eligibility check against the company profile.
    if profile is not None:
        parts.append(f"<h3>Turnover check for {escape(profile['name'])}</h3>")
        parts.append(turnover_check(pages, profile, notice.get("publication-date"), output))

    # Topic evidence: English topic labels over Italian clauses, with citations.
    parts.append("<h3>Explore the source documents</h3>")
    for topic in TOPICS:
        results = passages(pages, topic)
        parts.append(f"<details><summary>{escape(topic)} ({len(results)} passages)</summary>")
        for path, page, excerpt in results:
            parts.append(f"<blockquote>{escape(excerpt)}<br>{citation(path, page, output)}</blockquote>")
        if not results:
            parts.append("<p>No matching passage found in the indexed PDFs.</p>")
        parts.append("</details>")
    # Show the buyer's full attachment inventory, including skipped files.
    for inventory in inventories:
        listing = json.loads(inventory.read_text())
        parts.append(
            f"<details><summary>Buyer attachment list: {listing['saved']} of {listing['listed']} saved</summary><ul>"
        )
        for entry in listing["attachments"]:
            result = "saved" if entry["status"] == "saved" else entry.get("reason", "review")
            if entry.get("older_revision"):
                result += " (earlier revision)"
            label = escape(entry["name"])
            if entry.get("path") and Path(entry["path"]).suffix.lower() in (".pdf", ".docx"):
                href = quote(os.path.relpath(entry["path"], output.parent))
                label = f'<a href="{href}">{label}</a>'
            parts.append(f"<li>{label} — {escape(result)}</li>")
        parts.append("</ul></details>")
    return "\n".join(parts) + "</article>"


def company_shortlist(db, profile, tender_id):
    """Rank tenders with the matching engine and render a short HTML list."""
    results = evaluate_database(db, profile, tender_id=tender_id)
    summary = summarize(results)
    matches = [item for item in results if item["decision"] in ("shortlist", "review")]
    heading = f"<section><h2>Shortlist for {escape(profile['name'])}</h2>"
    counts = ", ".join(
        f"{summary[name]} {name}" for name in sorted(summary, key=lambda key: (key != "shortlist", key))
    )
    summary_text = (
        f"<p>{len(matches)} shortlisted or review matches across {len(results)} notices"
        f" ({escape(counts)}). Each match lists its signals and citations.</p>"
    )
    items = []
    for item in matches:
        reasons = " ".join(
            f"{signal['name']} ({signal['status']}): {signal['detail']}"
            for signal in item["signals"]
            if signal["status"] != "not_applicable"
        )
        items.append(
            f'<li><a href="https://ted.europa.eu/en/notice/-/detail/{quote(item["tender_id"])}">'
            f"{escape(item['buyer'] or item['tender_id'])}</a> · {escape(item['decision'])} "
            f"· {item['score']}/100 · deadline {escape(item['deadline'] or 'unknown')}"
            f"<br>{escape(item['title'] or item['tender_id'])}"
            f"<br><small>{escape(reasons)}</small></li>"
        )
    return heading + summary_text + "<ol>" + "".join(items) + "</ol></section>"


def main():
    """CLI: read tenders from SQLite and write the static HTML briefing."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tender-id", help="Include only this notice")
    parser.add_argument("--profile", type=Path, help="Include a company shortlist using this JSON profile")
    parser.add_argument("--output", type=Path, default=DATA_DIR / "briefings.html")
    args = parser.parse_args()

    # Only tenders with a recorded local file list are candidates.
    sql = "SELECT tender_id,title,buyer,raw_path,local_paths FROM tenders WHERE local_paths IS NOT NULL"
    params = ()
    if args.tender_id:
        sql += " AND tender_id=?"
        params = (args.tender_id,)
    with database() as db:
        shortlist = ""
        profile = None
        if args.profile:
            try:
                profile = json.loads(args.profile.read_text(encoding="utf-8"))
                if not isinstance(profile, dict):
                    raise ValueError("Expected a JSON object.")
                shortlist = company_shortlist(db, profile, args.tender_id)
            except (OSError, ValueError) as exc:
                parser.error(str(exc))
        cards = [
            briefing(db, row, args.output, profile)
            for row in db.execute(sql + " ORDER BY publication_date DESC", params)
        ]
    cards = list(filter(None, cards))
    if not cards and not shortlist:
        parser.exit(1, "No downloaded PDFs for this selection.\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8"><title>Tender briefings</title>
<style>body{font:17px/1.5 system-ui;max-width:56rem;margin:2rem auto;padding:0 1rem;color:#223344}
article{border-top:2px solid #39776c;padding:1rem 0}blockquote{border-left:3px solid #aaa;margin-left:0;padding-left:1rem}
a{color:#135e7b}</style><h1>Tender briefings</h1>"""
        + shortlist
        + "\n".join(cards)
        + "</html>",
        encoding="utf-8",
    )
    print(f"Saved {len(cards)} tender briefings to {args.output}")


if __name__ == "__main__":
    main()
