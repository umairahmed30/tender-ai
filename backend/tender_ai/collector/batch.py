"""Collect recent Italian contract notices and their buyer documents.

This is the main ingestion orchestrator:
1. Take queued/pending tenders (and optionally fetch fresh ones from TED).
2. For each tender, try its buyer links and the TED notice PDF.
3. Save documents and a status in SQLite, plus a per-batch JSON report.
"""

import argparse
import hashlib
import json
import logging
import queue
import re
import subprocess
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

from tender_ai.collector import site_rules
from tender_ai.collector.crawler import discover, provider, public_get
from tender_ai.collector.notice_pdf import safe_folder, ted_pdf_urls, try_download_pdf
from tender_ai.collector.outcomes import BY_HAND, has_documents, problem
from tender_ai.collector.portals.asmecomm import VerificationRequired, download_documents, is_buyer_page
from tender_ai.collector.start_pages import notice_context
from tender_ai.core.config import DATA_DIR, DOCS_DIR, HEADERS
from tender_ai.database.connection import database
from tender_ai.database.notices import add_files, latest_deadlines, official_notice, rome_now
from tender_ai.database.pages import create_pages
from tender_ai.ted.fetch_notices import ingest_ted

logger = logging.getLogger(__name__)

# Different sites are visited side by side. One provider never gets two visits at the same time.
SITES_AT_ONCE = 20
# A site that did not answer from this computer is tried again after this many days.
SILENT_DAYS = 3
HUMAN_CHECK = "Human verification required"
_TED_CLOSED_UNTIL = [0.0]
_TURNS = defaultdict(threading.Lock)
_TURNS_GUARD = threading.Lock()


def provider_of(url):
    """Return the provider behind a link, or an empty text for a link that is not valid."""
    try:
        return provider(urlsplit(url).hostname or "")
    except ValueError:
        return ""


@contextmanager
def turn(url):
    """Wait until no other tender is being collected from the same provider."""
    with _TURNS_GUARD:
        lock = _TURNS[provider_of(url)]
    with lock:
        yield


def buyer_links(links, notice):
    """Return the buyer pages of a tender: the documents page, or else the page for sending offers."""
    notice = notice or {}
    names = ("BT-15-Lot", "document-url-lot", "submission-url-lot")
    urls = links.get("buyer_pages") or next((notice[name] for name in names if notice.get(name)), [])
    return [urls] if isinstance(urls, str) else urls


def collect(tender_id, links, notice_data=None):
    """Find and download the documents for one tender.

    Returns a result dict with the final status, the buyer domains tried, the
    saved file paths, the TED notice PDF (if any) and a list of human-readable
    notes explaining failures or review items.
    """
    # Buyer portal links come from the stored API metadata or the raw notice.
    urls = buyer_links(links, notice_data)
    paths, notes, domains = [], [], []
    status = "no_buyer_link"
    notice_pdf = None

    # No buyer link: fall back to the TED notice PDF and mine it for links.
    if not urls:
        notice, reason = _notice_pdf(tender_id, links, notes, "TED notice")
        if not notice.exists():
            status = "needs_verification" if reason == HUMAN_CHECK else "notice_download_failed"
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
        notes.append("The notice has no link to the buyer's documents.")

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


def saved_notice(raw_path, tender_id):
    """Return the notice. The official data is newer than the saved search result and has the titles of the lots."""
    return notice_context(raw_path, tender_id) | official_notice(tender_id)


def collect_many(rows, work, limit=None, first=()):
    """Collect several tenders, visiting a few providers at once.

    ``rows`` holds (tender ID, stored links, raw notice path). Tenders of one
    provider are visited one after another with a pause between them. Yields
    (tender ID, result) as soon as each is ready. A tender that fails is logged
    and yields None, so it cannot stop the others. After ``limit`` seconds no new
    visit starts: the tenders that are left wait for the next update. Tenders in
    ``first`` go before the others of their provider.
    """
    groups = defaultdict(list)
    for tid, raw, raw_path in sorted(rows, key=lambda row: row[0] not in first):
        links = json.loads(raw or "{}")
        # Opening the notice takes time, so it waits for the visit when the link is known without it.
        urls = links.get("buyer_pages") or buyer_links(links, saved_notice(raw_path, tid))
        groups[provider_of(urls[0]) if urls else ""].append((tid, links, raw_path))
    ready, stop = queue.Queue(), threading.Event()
    end = time.monotonic() + limit if limit else float("inf")

    def visit(group):
        for position, (tid, links, raw_path) in enumerate(group):
            if position:
                time.sleep(1)  # Be polite to buyer portals.
            if stop.is_set():
                return
            if time.monotonic() >= end:
                for _ in group[position:]:
                    ready.put(None)
                return
            try:
                result = work(tid, links, saved_notice(raw_path, tid))
            except Exception as exc:
                logger.warning("Could not collect %s: %s: %s", tid, type(exc).__name__, exc)
                result = None
            ready.put((tid, result))

    pool = ThreadPoolExecutor(SITES_AT_ONCE, thread_name_prefix="collect")
    try:
        # The provider with the most tenders takes longest, so it starts early.
        for group in sorted(groups.values(), key=lambda group: (group[0][0] not in first, -len(group))):
            pool.submit(visit, group)
        for _ in range(sum(map(len, groups.values()))):
            visited = ready.get()
            if visited:
                yield visited
    finally:
        stop.set()
        pool.shutdown(cancel_futures=True)


def report_changes(saved, work):
    """Wrap a visit, so its result also lists the files that are new or have other content.

    ``saved`` maps each tender to the file paths known before the visit.
    """

    def digest(path):
        return hashlib.sha256(Path(path).read_bytes()).digest() if Path(path).is_file() else None

    def visit(tid, links, notice):
        before = {path: digest(path) for path in saved[tid]}
        # Unchanged downloads are served from cache.
        result = work(tid, links, notice)
        changed = [path for path in result["files"] if before.get(path) != digest(path)]
        return result | {"changed": changed}

    return visit


def forget_old_text(db, tid, changed, saved):
    """Remove the text of replaced files, so they are read again."""
    replaced = [(tid, path) for path in changed if path in saved]
    if replaced:
        create_pages(db)
        db.executemany("DELETE FROM document_pages WHERE tender_id=? AND path=?", replaced)


def _notice_pdf(tender_id, links, notes, label):
    """Download TED's PDF of the notice once. Returns the file and why it is missing, if it is."""
    reason, sources = None, ted_pdf_urls(json.dumps(links), tender_id)
    if sources and time.monotonic() < _TED_CLOSED_UNTIL[0]:
        # TED keeps asking for a person once it started, so asking again only costs time.
        return DOCS_DIR / safe_folder(tender_id) / "ted_notice.pdf", HUMAN_CHECK
    folder = DOCS_DIR / safe_folder(tender_id)
    notice = folder / "ted_notice.pdf"
    if not notice.exists():
        for link in sources:
            with turn(link):
                ok, reason = try_download_pdf(link, notice)
            notes.append(f"{label}: {reason}")
            if reason == HUMAN_CHECK:
                _TED_CLOSED_UNTIL[0] = time.monotonic() + 3600
            if ok or reason == HUMAN_CHECK:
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
    """Visit each buyer page of a tender. One page that fails does not stop the others."""
    # Try every distinct buyer/document URL. Results accumulate across URLs.
    for url in dict.fromkeys(urls):
        try:
            domains.append(urlsplit(url).netloc or url)
            with turn(url):
                status = _collect_buyer(tender_id, url, paths, notes, notice_data, status)
        except VerificationRequired as exc:
            status = "needs_verification"
            notes.append(f"Needs review: {url}: {exc}")
            continue
        except (OSError, ValueError, requests.RequestException) as exc:
            status = "download_error"
            notes.append(f"Needs review: {url}: {exc}")
    return status


def _collect_buyer(tender_id, url, paths, notes, notice_data, status):
    """Collect from one buyer page and return the updated status."""
    folder = DOCS_DIR / safe_folder(tender_id)
    if not is_buyer_page(url):
        # Generic portal: discover PDFs without crawling the whole site.
        found = list(discover(url, folder, HEADERS, notes.append, notice_data))
        paths.extend(map(str, found))
        if not found:
            notes.append(f"No public buyer PDF identified at {url}")
            return "review_required"
        return status
    # ASMECOMM-style page with a structured attachment table.
    with requests.Session() as session:
        if refused := site_rules.refusal(session, url, HEADERS, public_get):
            notes.append(f"Needs review: {refused}")
            return "review_required"
    if status in ("no_buyer_link", "unsupported_platform"):
        status = "no_matching_documents"
    previous_count = len(paths)
    for kind, path in download_documents(url, folder, HEADERS, notes.append):
        paths.append(str(path))
        notes.append(f"{kind}: {path.name}")
    if len(paths) == previous_count:
        notes.append(f"Needs review: no selected files at {url}")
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
                    with turn(candidate):
                        if is_buyer_page(candidate):
                            found = download_documents(candidate, folder, HEADERS, notes.append)
                            paths.extend(str(path) for _, path in found)
                        else:
                            found = discover(candidate, folder, HEADERS, notes.append, notice_data)
                            paths.extend(map(str, found))
    except (ValueError, OSError, requests.RequestException, subprocess.SubprocessError) as exc:
        notes.append(f"Notice fallback: {exc}")


def main():
    """Choose which tenders to visit: one, the waiting ones, or those without files."""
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
    mode.add_argument("--tender-id", help="Visit the buyer of this tender only")
    args = parser.parse_args()
    if args.tender_id:
        found = run_batch(1, tender_id=args.tender_id)
        if not found:
            parser.exit(1, "This tender is not saved.\n")
        print("\n".join(found[0]["details"]))
        return
    maximum = 500 if args.pending_only else 100
    if not 1 <= args.limit <= maximum:
        parser.error(f"Choose a batch size between 1 and {maximum}.")
    run_batch(args.limit, retry=args.retry, pending_only=args.pending_only)


def _open_first(db, ids):
    """Leave out closed tenders and sort the others by their deadline."""
    latest = latest_deadlines(db)
    today = rome_now()[:10]
    # A tender without a known deadline counts as open and comes last.
    last_day = {tid: max(latest.get(tid) or ["9999"]) for tid in ids}
    return sorted((tid for tid in ids if last_day[tid] >= today), key=lambda tid: (last_day[tid], tid))


def _select_tenders(db, limit, retry, pending_only):
    """Choose which notices to process before opening any buyer pages."""
    if pending_only:
        # Tenders that close first come first. Closed ones no longer need their documents.
        rows = db.execute("""
            SELECT tender_id FROM tenders t
            WHERE download_status = 'pending' OR (download_status = 'notice_only'
                AND NOT EXISTS (SELECT 1 FROM collection_results r WHERE r.tender_id = t.tender_id))
        """)
        ids = _open_first(db, [row[0] for row in rows])[:limit]
    elif retry:
        # Files are missing here: visit the tenders that waited longest since the last attempt.
        # Sites that refuse tools are left to a person.
        rows = db.execute(
            """
            SELECT t.tender_id, t.local_paths, r.result, MAX(r.batch_id) AS last
            FROM tenders t JOIN collection_results r USING(tender_id)
            GROUP BY t.tender_id ORDER BY last, t.tender_id
            """
        )
        lately = (datetime.now(timezone.utc) - timedelta(days=SILENT_DAYS)).strftime("%Y%m%dT%H%M%S")
        waiting = [
            tid
            for tid, paths, result, last in rows
            if not has_documents(json.loads(paths or "[]"))
            and problem(json.loads(result)) not in BY_HAND
            and not (last > lately and "does not answer from this computer" in result)
        ]
        still_open = set(_open_first(db, waiting))
        ids = [tid for tid in waiting if tid in still_open][:limit]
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


def _save_result(db, stamp, tid, result):
    """Keep existing files and record each attempt for the next retry pass."""
    notice = [result["notice_pdf"]] if result.get("notice_pdf") else []
    add_files(db, tid, result["files"], status=result["status"])
    add_files(db, tid, notice, keep_summary=True)
    db.execute("INSERT INTO collection_results VALUES (?,?,?)", (stamp, tid, json.dumps(result)))
    db.commit()


def run_batch(
    limit=10,
    retry=False,
    pending_only=False,
    progress=None,
    tender_id=None,
    time_limit=None,
    on_files=None,
    first=(),
):
    """Process a batch of tenders and persist one result row per attempt.

    Normal mode mixes fresh TED results with queued work; retry mode revisits
    tenders whose previous collection was incomplete, oldest attempt first.
    ``on_files`` is called with the ID of each tender that got new files.
    """
    # A batch_id groups all attempts made in this run.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with database(initialize=True) as db:
        ids = [tender_id] if tender_id else _select_tenders(db, limit, retry, pending_only)
        rows = [
            db.execute(
                "SELECT tender_id, doc_urls, raw_path, local_paths FROM tenders WHERE tender_id=?", (tid,)
            ).fetchone()
            for tid in ids
        ]
        rows = [row for row in rows if row]
        saved = {row[0]: json.loads(row[3] or "[]") for row in rows}
        visits = collect_many([row[:3] for row in rows], report_changes(saved, collect), time_limit, first)
        results = []
        for done, (tid, result) in enumerate(visits, 1):
            if progress:
                progress(done, len(rows))
            if result is None:
                continue
            results.append(result)

            # Persist the outcome and the cumulative file list for this tender.
            forget_old_text(db, tid, result["changed"], saved[tid])
            _save_result(db, stamp, tid, result)
            if on_files and result["changed"]:
                on_files(tid)
            logger.info("tender=%s status=%s domains=%s", tid, result["status"], ", ".join(result["domains"]))
    output = (DATA_DIR / "batches") / f"{stamp}.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    if len(rows) > len(results):
        print(f"{len(rows) - len(results)} tenders are left for the next update.")
    print(f"Checked {len(results)} of {limit} requested:", dict(Counter(r["status"] for r in results)))
    print("Report:", output)
    return results
