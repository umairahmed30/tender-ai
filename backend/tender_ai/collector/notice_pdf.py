"""Shared TED PDF helpers used by both collection commands."""

import json
import pathlib
import re

import requests

from tender_ai.core.config import HEADERS


def safe_folder(tender_id: str) -> str:
    """Turn a notice ID into a filesystem-safe directory name."""
    return re.sub(r"[^a-zA-Z0-9_-]", "_", tender_id)


def ted_pdf_urls(doc_urls_raw: str, tender_id: str) -> list[str]:
    """Use TED's supplied PDF links, preferring Italian and then English. ANAC has none."""
    try:
        links = json.loads(doc_urls_raw or "{}")
    except json.JSONDecodeError:
        links = {}

    urls = []
    # Try both TED link formats ("pdf" and "pdfs"), preferring Italian.
    for fmt in ("pdf", "pdfs"):
        language_links = links.get(fmt, {}) if isinstance(links, dict) else {}
        if not isinstance(language_links, dict):
            continue
        for language in ("ITA", "ENG"):
            url = language_links.get(language)
            if url and url not in urls:
                urls.append(url)
                break

    # Fallback for older records that did not store language links.
    if not urls and re.fullmatch(r"\d+-\d{4}", tender_id):
        urls.append(f"https://ted.europa.eu/it/notice/{tender_id}/pdf")
    return urls


def try_download_pdf(url: str, dest_path: pathlib.Path) -> tuple[bool, str]:
    """Download a PDF and return a useful explanation when the attempt fails."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
        content_type = resp.headers.get("Content-Type", "").lower()
        if b"<title>human verification</title>" in resp.content[:8192].lower():
            return False, "Human verification required"
        if resp.status_code == 200 and resp.content.startswith(b"%PDF-"):
            try:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_bytes(resp.content)
            except OSError as exc:
                return False, f"could not save file: {exc}"
            return True, f"saved {len(resp.content)} bytes from {resp.url}"

        if resp.status_code != 200:
            reason = f"HTTP {resp.status_code}"
            allow = resp.headers.get("Allow")
            if allow:
                reason += f" (Allow: {allow})"
        else:
            reason = f"response was not a PDF (Content-Type: {content_type or 'missing'})"
        body_hint = " ".join(resp.text.split())[:180]
        if body_hint:
            reason += f"; response: {body_hint}"
        return False, f"{reason}; final URL: {resp.url}"
    except requests.RequestException as exc:
        return False, f"request error: {type(exc).__name__}: {exc}"
