"""Check value, eligibility and penalty evidence for the saved deadline audit cohort."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from urllib.parse import quote

from tender_ai.core.config import EXTRACTIONS_DIR
from tender_ai.document_processing.document_text import Page, extract_pages
from tender_ai.extraction.extract import extract, tender_files
from tender_ai.extraction.verification import LABELS as ALL_FIELDS
from tender_ai.extraction.verification import STATUS

ROOT = EXTRACTIONS_DIR
OCR_VERSION = 2
LABELS = {"contract_value": "Contract value", "eligibility": "Eligibility", "penalties": "Penalties"}


def load_pages(tid, paths, refresh):
    """Cache text for repeated checks. Refresh after changing OCR or conversion settings."""
    cache = ROOT / "audit_pages"
    cache.mkdir(exist_ok=True)
    locations = {path: cache / f"{tid}-{i}.json" for i, path in enumerate(paths)}

    def read(path):
        dest = locations[path]
        stamp = path.stat().st_mtime_ns
        if not refresh and dest.exists():
            saved = json.loads(dest.read_text())
            needs_ocr_refresh = saved.get("ocr_version") != OCR_VERSION and any(
                page["method"].endswith("ocr") or page["review"] for page in saved["pages"]
            )
            if saved["path"] == str(path) and saved["mtime"] == stamp and not needs_ocr_refresh:
                return [Page(**p) for p in saved["pages"]]
        pages = extract_pages(path)
        saved = dict(path=str(path), mtime=stamp, ocr_version=OCR_VERSION, pages=[asdict(p) for p in pages])
        temp = dest.with_suffix(".tmp")
        temp.write_text(json.dumps(saved, ensure_ascii=False))
        temp.replace(dest)
        return pages

    return read


def summarize(tid, paths, result):
    """Condense one extraction into a row for the field audit."""
    pages = {
        (doc["path"], page["number"]): " ".join(page["text"].split())
        for doc in result["documents"]
        for page in doc["pages"]
    }
    findings = {}
    for key in LABELS:
        matches = result["fields"][key]
        for item in matches:
            source = pages.get((item["source"], item["page"]), "")
            if (
                not item["evidence"]
                or item["evidence"] not in source
                or item["value"] not in item["evidence"]
            ):
                raise ValueError(f"Untraceable passage in {tid}, {key}, {item['source']} p. {item['page']}")
        findings[key] = matches
    for key in ("deadline", "cpv"):
        findings[key] = result["fields"][key]
    return dict(
        verification=result["verification"],
        deadline_summary=result["deadline_summary"],
        tender=tid,
        files=len(paths),
        read=len(result["documents"]),
        pages=len(pages),
        ai=result["ai"]["status"],
        findings=findings,
        warnings=[
            w for w in result["warnings"] if "could not be read" in w or " p. " in w or "AI unavailable" in w
        ],
    )


def report(rows):
    """Render the field audit as a Markdown report."""
    totals = Counter(k for row in rows for k, matches in row["findings"].items() if matches)
    lines = [
        "# Tender document review",
        "",
        f"Checked {len(rows)} tenders and {sum(r['pages'] for r in rows):,} pages. "
        f"Read {sum(r['read'] for r in rows)} of {sum(r['files'] for r in rows)} listed files.",
        "",
        "A match means a passage was found on the cited page. These counts measure coverage. "
        "They do not establish the correct final price, bidder eligibility or every penalty.",
        "",
        "| Field | With a passage | No match |",
        "| --- | ---: | ---: |",
    ]
    for key, label in LABELS.items():
        lines.append(f"| {label} | {totals[key]} | {len(rows) - totals[key]} |")
    lines.extend(
        [
            "",
            "Each section shows the first result per field. Check the linked pages for the applicable lot, options and conditions. "
            "[All matches and file warnings](field_audit.json) are available separately.",
        ]
    )
    for row in rows:
        lines.extend(["", f"## {row['tender']}", ""])
        if row["read"] < row["files"]:
            lines.append(f"Only {row['read']} of {row['files']} files were read. See the file warnings.")
        for key, label in LABELS.items():
            matches = row["findings"][key]
            if not matches:
                lines.append(f"- **{label}** — No match")
                continue
            top = matches[0]
            source = quote(top["source"])
            page = top["page"]
            evidence = top["evidence"].replace("<", "&lt;").replace(">", "&gt;")
            if key == "eligibility" and top["source"].lower().endswith(".xml"):
                label += " (questionnaire only, verify applicability)"
            if key == "contract_value":
                label += f" ({top['basis']})"
            if top["review"]:
                label += " · review"
            lines.append(f"- **{label}** — {evidence} [Page {page}](../../{source}#page={page})")
    return "\n".join(lines) + "\n"


def verification_report(rows):
    """Show which extracted values need a second look and why."""
    lines = [
        "# Evidence check",
        "",
        f"Reviewed {len(rows)} tenders using saved files. Each status applies to one field in one tender.",
        "",
        "**Supported** means the cited text contains the value and the checks found no reason to flag it. "
        "**Needs review** means someone should check the source. **Missing** means no match in the files read.",
        "",
        "A status does not establish legal eligibility, completeness or the latest live deadline.",
        "",
        "| Field | Supported | Needs review | Missing |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key, label in ALL_FIELDS.items():
        counts = Counter(row["verification"][key]["status"] for row in rows)
        lines.append(f"| {label} | {counts['supported']} | {counts['review']} | {counts['missing']} |")
    lines.extend(["", "[Open all passages and file warnings](field_audit.json)", ""])
    for row in rows:
        lines.extend([f"## {row['tender']}", ""])
        if row["warnings"]:
            lines.append(
                f"File or page warnings recorded — {len(row['warnings'])}. See the detailed results for this tender."
            )
            lines.append("")
        for key, label in ALL_FIELDS.items():
            check = row["verification"][key]
            items = row["findings"][key]
            reasons = " ".join(check["reasons"])
            lines.append(f"- **{label} · {STATUS[check['status']]}** — {reasons}")
            if key == "deadline" and row["deadline_summary"]["ted_dates"]:
                lines.append("  - Saved TED dates — " + ", ".join(row["deadline_summary"]["ted_dates"]))
            seen = set()
            for item in items:
                value = item["value"]
                if value in seen:
                    continue
                if key == "contract_value":
                    if item["basis"] == "possible related amount" and seen:
                        continue
                    preview = item["basis"] + " — " + value
                else:
                    preview = value if len(value) <= 250 else value[:250] + "…"
                seen.add(value)
                path = quote(item["source"])
                page = item["page"]
                preview = preview.replace("<", "&lt;").replace(">", "&gt;")
                lines.append(f"  - {preview} [Page {page}](../../{path}#page={page})")
                if key in ("eligibility", "penalties"):
                    break
        lines.append("")
    return "\n".join(lines)


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Re-read even unchanged files")
    args = parser.parse_args()
    cohort = ROOT / "deadline_audit.json"
    if not cohort.exists():
        parser.error("Run src/check_extraction.py --inspect-missing first to select the same tenders.")
    rows = []
    for item in json.loads(cohort.read_text()):
        tid = item["tender"]
        paths, dates = tender_files(tid)
        result = extract(paths, dates, ai=True, page_reader=load_pages(tid, paths, args.refresh))
        rows.append(summarize(tid, paths, result))
        print(tid, rows[-1]["pages"], flush=True)
    output = report(rows)
    (ROOT / "field_audit.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    (ROOT / "field_review.md").write_text(output)
    (ROOT / "verification.md").write_text(verification_report(rows))
    print(output.split("Each section")[0])


if __name__ == "__main__":
    main()
