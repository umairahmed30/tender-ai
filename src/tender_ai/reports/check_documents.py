"""Check saved bidding files against common document types for every notice.

The output is a CSV coverage report per tender: which standard document
classes were found (instructions, specifications, application, pricing),
which are missing, and what still needs manual review. This is the source of
the "share of tenders with usable documents" number.
"""

import argparse
import base64
import csv
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from tender_ai.core.config import DATA_DIR, DOCS_DIR
from tender_ai.database.connection import database
from tender_ai.database.notices import buyer_files
from tender_ai.downloader.bid_files import normalize, selection
from tender_ai.downloader.notice_pdf import safe_folder

REPORT = DATA_DIR / "document_coverage.csv"

# The four document classes needed to prepare a bid.
CHECKS = {
    "Instructions": r"disciplinare (?!tecnico)|disciplinaregara|^disciplinare$|capitolato d oneri|bidding instructions|instructions to bidders",
    "Specifications": r"capitolato (?!d oneri)|disciplinare tecnico|specifiche tecniche|technical specifications|norme tecniche",
    "Application": r"(?:domanda|istanza) (?:di )?partecipazione|istanza (?:di )?ammissione|application form",
    "Pricing": r"off(?:erta)? (?:eco|economica)\b|schema offerta\b|price (?:form|schedule)|pricing schedule|bill of quantities",
}
# Supporting documents worth reporting but not required for a complete pack.
EXTRA = {
    "Declarations": r"dgue|espd|dichiarazion|dich sost|patto (?:di )?integrit|qualificationapplicationrequest",
    "Contract": r"schema (?:(?:di|del) )?(?:contratto|aq)|draft contract|contract terms",
    "Updates": r"chiariment|rettifica|proroga|posticipo termini|errata corrige|addendum",
}


def inventory(folder):
    """Read attachment manifests and return file labels and review notes."""
    labels, excluded, review = {}, set(), []
    for manifest in sorted(folder.glob("attachments-*.json")):
        try:
            listing = json.loads(manifest.read_text())
        except (OSError, ValueError):
            review.append(f"Unreadable attachment list {manifest.name}")
            continue
        review.extend(listing.get("review", []))
        for entry in listing.get("attachments", []):
            name = entry.get("name", "")
            if entry.get("status") == "review":
                review.append(name + " - " + entry.get("reason", "check attachment"))
            review.extend(entry.get("review_members", []))
            if entry.get("path"):
                path = Path(entry["path"])
                labels[path] = name
                if entry.get("older_revision") or entry.get("status") == "skipped":
                    excluded.add(path)
            for path, member in entry.get("member_names", {}).items():
                labels[Path(path)] = Path(member).name
    return labels, excluded, review


def source_name(path):
    """Recover the original attachment name from an opaque download URL."""
    metadata = path.with_suffix(".json")
    if not path.name.startswith("buyer-") or not metadata.is_file():
        return ""
    try:
        url = urlsplit(json.loads(metadata.read_text())["url"])
        params = parse_qs(url.query)
        if "TECHVALUE" in params:
            return params["TECHVALUE"][0].split("*", 1)[0]
        if url.path.endswith("/downloadFile.php") and "file" in params:
            return Path(params["file"][0]).name
        if url.path.endswith("/allegati/open.php") and "filename" in params:
            return base64.b64decode(params["filename"][0], validate=True).decode()
    except (KeyError, OSError, ValueError, TypeError):
        return ""
    return ""


def identify(path, name):
    """Return searchable text for a file, using a heading if no label exists.

    This is intentionally shallow: the first page/heading is enough to tell a
    disciplinare from a capitolato, so large documents are not fully parsed.
    """
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("File missing or empty")
    anonymous = not name and path.name.startswith("buyer-")
    if path.suffix.lower() == ".pdf":
        with path.open("rb") as stream:
            if not stream.read(5) == b"%PDF-":
                raise ValueError("Invalid PDF")
        if anonymous:
            result = subprocess.run(
                ["pdftotext", "-f", "1", "-l", "1", str(path), "-"],
                capture_output=True,
                timeout=12,
                check=True,
            )
            return normalize(result.stdout.decode(errors="replace"))[:180]
    if path.suffix.lower() in (".docx", ".xlsx", ".odt", ".ods"):
        with ZipFile(path) as archive:
            marker = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}.get(
                path.suffix.lower(), "content.xml"
            )
            if marker not in archive.namelist():
                raise ValueError("Invalid office document")
            if anonymous and marker == "word/document.xml":
                headings = []
                for part in ("word/header1.xml", marker):
                    if part in archive.namelist() and archive.getinfo(part).file_size <= 5_000_000:
                        xml = ElementTree.fromstring(archive.read(part))
                        headings.append(normalize(" ".join(xml.itertext()))[:360])
                return " ".join(headings)
    if path.suffix.lower() == ".xml":
        with path.open("rb") as stream:
            if b"QualificationApplicationRequest" in stream.read(1024):
                return "qualificationapplicationrequest"
    return normalize(name or path.name)


def inspect_notice(tender_id, status, paths, buyer_links=()):
    """Build one coverage row describing what was found for a tender."""
    folder = DOCS_DIR / safe_folder(tender_id)
    labels, excluded, review = inventory(folder)

    # Map each document class to the files that evidence it.
    evidence = {category: [] for category in {**CHECKS, **EXTRA}}
    count = 0
    for path in dict.fromkeys(map(Path, paths)):
        # Ignore the TED notice itself and superseded/skipped files.
        if path in excluded or path.name == "ted_notice.pdf" or "_ted_" in path.name:
            continue
        name = labels.get(path) or source_name(path)
        if selection(name or path.name)[0] == "skipped":
            continue
        try:
            text = identify(path, name)
        except (
            ValueError,
            OSError,
            BadZipFile,
            ElementTree.ParseError,
            RuntimeError,
            subprocess.SubprocessError,
        ) as exc:
            review.append(f"{path.name} - {exc}")
            continue
        count += 1
        for category, pattern in {**CHECKS, **EXTRA}.items():
            if re.search(pattern, text):
                evidence[category].append(str(path))

    missing = [label for label in CHECKS if not evidence[label]]
    if isinstance(buyer_links, str):
        buyer_links = [buyer_links]
    if status == "review_required" and any(
        urlsplit(u).hostname == "www.acquistinretepa.it" for u in buyer_links
    ):
        review.append("Check the original Acquisti in Rete listing for current documents")

    # Decide the headline result for the report.
    if not count:
        result = "Awaiting download" if status in ("pending", "batch_queued") else "No buyer files confirmed"
    elif missing:
        result = "Gaps to check"
    elif review or status not in ("buyer_docs_only", "ted_and_buyer_docs"):
        result = "Needs review"
    else:
        result = "Common types found"

    return {
        "Tender": tender_id,
        "Collection": status,
        "Result": result,
        "Buyer links": " | ".join(dict.fromkeys(buyer_links)),
        "Files checked": count,
        "Unconfirmed types": ", ".join(missing),
        **{label: " | ".join(files) for label, files in evidence.items()},
        "Review": " | ".join(dict.fromkeys(review)),
    }


def coverage(tender_id=None):
    """Inspect one tender or write the full CSV coverage report."""
    query = "SELECT tender_id, download_status, local_paths, doc_urls FROM tenders"
    params = ()
    if tender_id:
        query += " WHERE tender_id=?"
        params = (tender_id,)
    with database() as db:
        rows = [
            inspect_notice(
                tid,
                status,
                buyer_files(json.loads(paths or "[]")),
                json.loads(links or "{}").get("buyer_pages") or [],
            )
            for tid, status, paths, links in db.execute(query + " ORDER BY tender_id", params)
        ]
    if not rows:
        print("No matching notices.")
        return

    # Single-tender mode prints a readable summary instead of a CSV.
    if tender_id:
        for label, value in rows[0].items():
            if value:
                print(label, value, sep=" — ")
        return

    # Write the report atomically.
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=REPORT.parent, delete=False) as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    Path(out.name).replace(REPORT)
    print(f"Checked {len(rows)} notices. Report saved to {REPORT}")
    for result, total in Counter(row["Result"] for row in rows).items():
        print(f"{result} — {total}")


def main():
    """Run the command from the project root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tender-id", help="Print one notice's evidence and review items")
    coverage(parser.parse_args().tender_id)


if __name__ == "__main__":
    main()
