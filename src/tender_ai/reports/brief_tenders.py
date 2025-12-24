"""Build a local HTML briefing for tenders with downloaded PDFs.

The briefing is the current end-to-end prototype: it indexes each tender's
PDFs, extracts scoring and turnover requirements, checks them against a
company profile, and links every claim back to a PDF page. It also renders a
keyword-based shortlist of tenders that match the profile's services.
"""

import argparse
import json
import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from html import escape, unescape
from pathlib import Path
from urllib.parse import quote

from tender_ai.config import DATA_DIR, DOCS_DIR
from tender_ai.database import database
from tender_ai.reports.evidence import TOPICS, passages
from tender_ai.reports.search_pages import index_pages, score_rows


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
    rule = re.compile(
        r"fatturato globale maturato nei migliori tre anni degli ultimi cinque "
        r"precedenti a quello in cui è stata pubblicata la gara almeno pari (?:a )?€\s*"
        r"(\d{1,3}(?:\.\d{3})*,\d{2}) IVA esclusa",
        re.I,
    )
    # Require exactly one distinct amount across all PDFs; conflicting
    # clauses (common in Italian tender packs) go to manual review.
    clauses = [
        (match, path, page) for path, page, text in pages for match in rule.finditer(" ".join(text.split()))
    ]
    if not clauses or len({m[1] for m, _, _ in clauses}) != 1:
        return "<p>Manual review needed: no unambiguous euro minimum with a supported calculation period.</p>"
    match, path, page = clauses[0]
    minimum = Decimal(match[1].replace(".", "").replace(",", "."))
    source = citation(path, page, output)
    detail = f"<p>Minimum €{minimum:,.2f} excluding VAT, across the best three of the five preceding years. {source}</p>"
    # The rule uses the five years before publication; all five must exist.
    try:
        year = int(publication_date[:4])
        history = profile["annual_turnover_eur_ex_vat"]
        figures = [(Decimal(str(history[str(y)])), y) for y in range(year - 5, year)]
        if any(not amount.is_finite() or amount < 0 for amount, _ in figures):
            raise ValueError
    except (TypeError, KeyError, ValueError, InvalidOperation):
        return (
            detail
            + "<p>Insufficient data. Supply turnover excluding VAT for all five preceding years and a publication year.</p>"
        )

    # Sum the best three years and compare with the clause minimum.
    best = sorted(figures, reverse=True)[:3]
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
    """Rank tenders by service-keyword matches and deadline status.

    This is the placeholder for the real matching step: it only looks at
    notice titles, not CPV codes, revenue, certifications or region.
    """
    # Validate the profile shape early for clear error messages.
    services = profile.get("services")
    if not isinstance(profile.get("name"), str) or not isinstance(services, dict) or not services:
        raise ValueError("A profile needs a name and a services object.")
    for aliases in services.values():
        if (
            not isinstance(aliases, list)
            or not aliases
            or not all(isinstance(a, str) and a.strip() for a in aliases)
        ):
            raise ValueError("Give each service at least one search phrase.")

    query = "SELECT tender_id, title, buyer, raw_path FROM tenders"
    params = ()
    if tender_id:
        query += " WHERE tender_id=?"
        params = (tender_id,)
    matches = []
    scanned = 0
    today = date.today().isoformat()
    for tid, title, buyer, raw in db.execute(query, params):
        scanned += 1
        notice = raw_notices(raw).get(tid, {}) if raw and Path(raw).is_file() else {}
        titles = notice.get("notice-title", {})
        text = " ".join(unescape(" ".join([title or "", titles.get("eng", "")])).casefold().split())

        # A service matches when any of its aliases appears as a whole phrase.
        evidence = []
        for service, aliases in services.items():
            for phrase in aliases:
                if re.search(r"(?<!\w)" + re.escape(phrase.strip().casefold()) + r"(?!\w)", text):
                    evidence.append(f"{escape(service)} — “{escape(phrase)}”")
                    break
        if not evidence:
            continue

        # Sort key: upcoming/current deadlines (0), unknown (1), passed (2).
        dates = notice.get("deadline-receipt-tender-date-lot") or []
        if isinstance(dates, str):
            dates = [dates]
        days = sorted({d[:10] for d in dates if isinstance(d, str) and re.match(r"^\d{4}-\d{2}-\d{2}", d)})
        status = "Deadline unknown"
        bucket = 1
        if days:
            bucket = 0 if days[-1] >= today else 2
            status = "Recorded deadline" if len(days) == 1 else "Recorded lot deadlines"
            status += ": " + ", ".join(days)
            if bucket == 2:
                status += " (passed)"
        matches.append(
            (
                bucket,
                -len(evidence),
                tid,
                f'<li><a href="https://ted.europa.eu/en/notice/-/detail/{quote(tid)}">'
                f"{escape(buyer or tid)}</a> · {escape(status)}<br>{escape(unescape(title or tid))}"
                f"<br>Matched services: {'; '.join(evidence)}</li>",
            )
        )
    heading = f"<section><h2>Shortlist for {escape(profile['name'])}</h2>"
    summary = f"<p>{len(matches)} title matches across {scanned} notices. "
    summary += "Upcoming or same-day deadlines appear first, followed by unknown and past dates. Within each group, more matched services rank higher.</p>"
    return heading + summary + "<ol>" + "".join(m[3] for m in sorted(matches)) + "</ol></section>"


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
