"""Collect recent Italian contract notices and their buyer documents.

This is the main ingestion orchestrator:
1. Take queued/pending tenders (and optionally fetch fresh ones from TED).
2. For each tender, try its buyer links and the TED notice PDF.
3. Save documents and a status in SQLite, plus a per-batch JSON report.
"""

import argparse
import json
import logging
import re
import subprocess
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests

from tender_ai.core.config import DATA_DIR, DOCS_DIR, HEADERS
from tender_ai.database.connection import database
from tender_ai.database.notices import buyer_files
from tender_ai.downloader.notice_pdf import safe_folder, ted_pdf_urls, try_download_pdf
from tender_ai.downloader.portals.asmecomm import VerificationRequired, download_documents, is_buyer_page
from tender_ai.downloader.public_pdf import discover
from tender_ai.downloader.tender_directory import notice_context
from tender_ai.ingestion.ingest_ted import ingest_ted

logger = logging.getLogger(__name__)

# Sites where automated collection has worked. Others often need a browser.
WORKING_HOSTS = (
    "centraleacquisti.regione.lazio.it",
    "intercenter.regione.emilia-romagna.it",
    "www.empulia.it",
)


def works_unattended(notice):
    """True when a TED notice links to a site family that this tool can collect from."""
    links = notice.get("BT-15-Lot") or []
    for link in [links] if isinstance(links, str) else links:
        parts = urlsplit(link)
        host = parts.hostname or ""
        if (
            host in WORKING_HOSTS
            or host.endswith(".acquistitelematici.it")
            or parts.path == "/gare/dettaglio.php"
        ):
            return True
    return False


def collect(tender_id, links, notice_data=None):
    """Find and download the documents for one tender.

    Returns a result dict with the final status, the buyer domains tried, the
    saved file paths, the TED notice PDF (if any) and a list of human-readable
    notes explaining failures or review items.
    """
    # Buyer portal links come from the stored API metadata or the raw notice.
    urls = links.get("buyer_pages") or (notice_data or {}).get("BT-15-Lot") or []
    if isinstance(urls, str):
        urls = [urls]
    paths, notes, domains = [], [], []
    status = "no_buyer_link"
    notice_pdf = None

    # No buyer link: fall back to the TED notice PDF and mine it for links.
    if not urls:
        notice, reason = _notice_pdf(tender_id, links, notes, "TED notice")
        if not notice.exists():
            status = (
                "needs_verification" if reason == "Human verification required" else "notice_download_failed"
            )
        else:
            notice_pdf = str(notice)
            urls, status = _notice_links(notice, notes)
    status = _collect_buyers(tender_id, urls, paths, notes, domains, notice_data, status)
    # Last resort when a buyer link was present but produced no files: the TED
    # notice may contain a more specific "procurement documents" link.
    if links.get("buyer_pages") and not paths and status != "needs_verification":
        notice, _ = _notice_pdf(tender_id, links, notes, "Notice fallback")
        if notice.is_file():
            notice_pdf = str(notice)
            _try_procurement_links(notice, urls, notes, paths, notice_data)
    if not urls:
        notes.append("TED supplied no buyer document URL.")

    # Final status precedence: a successful download with any unresolved
    # issue is still "review_required"; only clean downloads are final.
    if status == "no_matching_documents" and any("no matching attachment" not in n for n in notes):
        status = "review_required"
    if paths:
        incomplete = status in ("download_error", "needs_verification", "review_required") or any(
            note.startswith("Needs review:") for note in notes
        )
        status = "review_required" if incomplete else "buyer_docs_only"
    return dict(
        tender_id=tender_id,
        status=status,
        domains=domains,
        notice_pdf=notice_pdf,
        files=list(dict.fromkeys(paths)),
        details=notes,
    )


def _notice_pdf(tender_id, links, notes, label):
    reason = None
    folder = DOCS_DIR / safe_folder(tender_id)
    notice = folder / "ted_notice.pdf"
    if not notice.exists():
        for link in ted_pdf_urls(json.dumps(links), tender_id):
            ok, reason = try_download_pdf(link, notice)
            notes.append(f"{label}: {reason}")
            if ok or reason == "Human verification required":
                break
    return notice, reason


def _notice_links(notice, notes):
    """Read clickable links and plain URLs because notices can use either."""
    status = "no_buyer_link"
    urls = []
    try:
        annotated = subprocess.check_output(["pdfinfo", "-url", str(notice)], text=True, timeout=30)
        body = subprocess.check_output(["pdftotext", "-layout", str(notice), "-"], text=True, timeout=30)
        candidates = [
            (m[1], m[2]) for m in re.finditer(r"^\s*(\d+)\s+Annotation\s+(https?://\S+)", annotated, re.M)
        ]
        for page, content in enumerate(body.split("\f"), 1):
            candidates.extend((page, u.rstrip(".,;)")) for u in re.findall(r"https?://[^\s<>]+", content))
        for page, link in candidates:
            if link not in urls and urlsplit(link).hostname != "ted.europa.eu":
                urls.append(link)
                notes.append(f"Notice PDF page {page}: {link}")
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        notes.append(f"Could not read notice links: {exc}")
        status = "review_required"
    return urls, status


def _collect_buyers(tender_id, urls, paths, notes, domains, notice_data, status):
    # Try every distinct buyer/document URL. Results accumulate across URLs.
    for url in dict.fromkeys(urls):
        try:
            domains.append(urlsplit(url).netloc or url)
            if not is_buyer_page(url):
                # Generic portal: discover PDFs without crawling the whole site.
                found = list(
                    discover(url, DOCS_DIR / safe_folder(tender_id), HEADERS, notes.append, notice_data)
                )
                paths.extend(map(str, found))
                if not found:
                    notes.append(f"No public buyer PDF identified at {url}")
                    status = "review_required"
                continue
            # ASMECOMM-style page with a structured attachment table.
            if status in ("no_buyer_link", "unsupported_platform"):
                status = "no_matching_documents"
            previous_count = len(paths)
            for kind, path in download_documents(
                url, DOCS_DIR / safe_folder(tender_id), HEADERS, notes.append
            ):
                paths.append(str(path))
                notes.append(f"{kind}: {path.name}")
            if len(paths) == previous_count:
                notes.append(f"Needs review: no selected files at {url}")
        except VerificationRequired as exc:
            status = "needs_verification"
            notes.append(f"Needs review: {url}: {exc}")
            continue
        except (OSError, ValueError, requests.RequestException) as exc:
            status = "download_error"
            notes.append(f"Needs review: {url}: {exc}")
    return status


def _try_procurement_links(notice, urls, notes, paths, notice_data):
    """Try up to five new links near a procurement documents heading."""
    folder = notice.parent
    try:
        body = subprocess.check_output(["pdftotext", "-layout", str(notice), "-"], text=True, timeout=30)
        seen = set(urls)
        for page, content in enumerate(body.split("\f"), 1):
            lines = content.splitlines()
            for i, line in enumerate(lines):
                if not re.search(
                    r"documenti di gara|documentazione di gara|procurement documents", line, re.I
                ):
                    continue
                for candidate in re.findall(r"https?://[^\s<>]+", " ".join(lines[i : i + 3])):
                    candidate = candidate.rstrip(".,;)")
                    if candidate in seen or len(seen) >= len(set(urls)) + 5:
                        continue
                    seen.add(candidate)
                    notes.append(f"Additional procurement link on notice page {page}: {candidate}")
                    if is_buyer_page(candidate):
                        paths.extend(
                            str(p) for _, p in download_documents(candidate, folder, HEADERS, notes.append)
                        )
                    else:
                        paths.extend(
                            str(p) for p in discover(candidate, folder, HEADERS, notes.append, notice_data)
                        )
    except (ValueError, OSError, requests.RequestException, subprocess.SubprocessError) as exc:
        notes.append(f"Notice fallback: {exc}")


def cli():
    """Parse the batch size and choose between retrying failures and collecting notices."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--retry", action="store_true", help="Revisit previously unresolved buyer links, oldest attempt first"
    )
    mode.add_argument(
        "--pending-only",
        action="store_true",
        help="Process existing pending notices without adding fresh ones",
    )
    mode.add_argument(
        "--working-sites",
        action="store_true",
        help="Add notices published 7 to 30 days ago on sites where collection usually works",
    )
    args = parser.parse_args()
    maximum = 500 if args.pending_only else 100
    if not 1 <= args.limit <= maximum:
        parser.error(f"Choose a batch size between 1 and {maximum}.")
    run_batch(args.limit, retry=args.retry, pending_only=args.pending_only, working_sites=args.working_sites)


def _select_tenders(db, limit, retry, pending_only, working_sites=False):
    """Choose which notices to process before opening any buyer pages."""
    if working_sites:
        # Buyers often publish their files several days after the TED notice.
        newest = (date.today() - timedelta(days=7)).strftime("%Y%m%d")
        oldest = (date.today() - timedelta(days=30)).strftime("%Y%m%d")
        query = (
            "buyer-country = ITA AND notice-type = cn-standard "
            f"AND publication-date >= {oldest} AND publication-date <= {newest} "
            "SORT BY publication-number DESC"
        )
        return ingest_ted(query, max_pages=40, limit=50, target=limit, accept=works_unattended)
    if pending_only:
        ids = [
            row[0]
            for row in db.execute(
                """
            SELECT tender_id FROM tenders WHERE download_status='pending'
            ORDER BY rowid LIMIT ?
        """,
                (limit,),
            )
        ]
    elif retry:
        # Revisit unresolved states, least-recently attempted first.
        ids = [
            r[0]
            for r in db.execute(
                """
            SELECT t.tender_id FROM tenders t LEFT JOIN collection_results r USING(tender_id)
            WHERE t.download_status IN ('unsupported_platform','public_listing_unavailable','review_required','download_error','no_matching_documents','failed','no_buyer_link','notice_download_failed','needs_verification','ted_pdf_only')
            GROUP BY t.tender_id ORDER BY COALESCE(MAX(r.batch_id), ''), t.tender_id LIMIT ?
            """,
                (limit,),
            )
        ]
    else:
        # Existing backlog: notices queued by ingestion or still pending.
        backlog = [
            row[0]
            for row in db.execute(
                """
            SELECT tender_id FROM tenders
            WHERE download_status IN ('batch_queued', 'pending')
            ORDER BY rowid LIMIT ?
        """,
                (limit,),
            )
        ]
        # Reserve half the batch for fresh notices while clearing the oldest work.
        reserved = min(len(backlog), (limit + 1) // 2)
        fresh = []
        if limit > reserved:
            # Only recent Italian standard notices are considered "fresh".
            since = (date.today() - timedelta(days=30)).strftime("%Y%m%d")
            query = f"buyer-country = ITA AND notice-type = cn-standard AND publication-date >= {since} SORT BY publication-number DESC"
            try:
                fresh = ingest_ted(query, max_pages=100, limit=50, target=limit - reserved)
            except (requests.RequestException, ValueError) as exc:
                # If TED is unavailable, keep working through the backlog.
                if not backlog:
                    raise
                logger.warning("TED search failed. Continuing with queued notices. %s", exc)
        ids = fresh + backlog[: limit - len(fresh)]

    return ids


def _save_result(db, stamp, tid, result, old_paths):
    """Keep existing files and record each attempt for the next retry pass."""
    paths = json.loads(old_paths or "[]")
    paths = (buyer_files(paths) if result["files"] else paths) + result["files"]
    if result.get("notice_pdf"):
        paths.append(result["notice_pdf"])
    db.execute(
        "UPDATE tenders SET download_status=?,local_paths=? WHERE tender_id=?",
        (result["status"], json.dumps(list(dict.fromkeys(paths))), tid),
    )
    db.execute("INSERT INTO collection_results VALUES (?,?,?)", (stamp, tid, json.dumps(result)))
    db.commit()


def run_batch(limit=10, retry=False, pending_only=False, working_sites=False):
    """Process a batch of tenders and persist one result row per attempt.

    Normal mode mixes fresh TED results with queued work; retry mode revisits
    tenders whose previous collection was incomplete, oldest attempt first.
    """
    # A batch_id groups all attempts made in this run.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with database(initialize=True) as db:
        ids = _select_tenders(db, limit, retry, pending_only, working_sites)
        results = []
        for tid in ids:
            links, raw_path, old_paths = db.execute(
                "SELECT doc_urls, raw_path, local_paths FROM tenders WHERE tender_id=?", (tid,)
            ).fetchone()
            result = collect(tid, json.loads(links), notice_context(raw_path, tid))
            results.append(result)

            # Persist the outcome and the cumulative file list for this tender.
            _save_result(db, stamp, tid, result, old_paths)
            logger.info("tender=%s status=%s domains=%s", tid, result["status"], ", ".join(result["domains"]))
            if result["files"] or pending_only:
                time.sleep(1)  # Be polite to buyer portals.
    output = (DATA_DIR / "batches") / f"{stamp}.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Checked {len(results)} of {limit} requested:", dict(Counter(r["status"] for r in results)))
    print("Report:", output)
    return results


if __name__ == "__main__":
    cli()
