"""Collect bid documents from ASMECOMM-style tender pages.

ASMECOMM (and the Sicilian ARPA instance) publish a public HTML page per
tender with a table of attachments. This module reads that table, picks the
latest revision of the bidding instructions, technical specifications and
application form, verifies checksums, decrypts signed .p7m files, and saves
the usable files under data/docs/<tender_id>/.
"""

import hashlib
import json
import re
import subprocess
import zipfile
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import requests

from tender_ai.collector.file_choice import PACKAGE, UNPUBLISHED, extract_selected, selection, unpublished

# Known portals that share the same attachment table layout.
HOSTS = {"piattaforma.asmecomm.it", "appalti.arpa.lavoripubblici.sicilia.it"}


def is_buyer_page(url):
    """True when the URL is a tender detail page on a supported portal."""
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc in HOSTS and parts.path == "/gare/dettaglio.php"


class AttachmentRows(HTMLParser):
    """Extract rows of class "allegato" (the attachment table) from the page.

    Each row keeps:
    - name: the visible link text (usually the filename)
    - text: the whole row text (used to find SHA-256 checksums)
    - href: the link target
    """

    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.in_link = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tr" and "allegato" in attrs.get("class", "").split():
            self.row = {"name": "", "text": "", "href": ""}
        if self.row is not None and tag == "a":
            self.in_link = True
            self.row["href"] = attrs.get("href", "")

    def handle_data(self, data):
        if self.row is not None:
            self.row["text"] += data
            if self.in_link:
                self.row["name"] += data

    def handle_endtag(self, tag):
        if tag == "a":
            self.in_link = False
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


# Filename patterns that identify the three documents most tenders require.
DOCUMENT_TYPES = {
    "Bidding instructions": r"disciplinare",
    "Technical specifications": r"capitolato",
    "Application form": r"domanda[ ._-]+(?:di[ ._-]+)?partecipazione",
}


class VerificationRequired(ValueError):
    """Raised when the buyer portal returns a human-verification page."""


def revision_info(filename):
    """Return (comparable filename without revision marker, revision number).

    Examples: "capitolato-rev.01.pdf" -> ("capitolato.pdf", 1),
              "disciplinare.pdf"      -> ("disciplinare.pdf", 0)
    """
    name = filename.casefold()
    match = re.search(r"[. _-]*rev(?:isione)?[. _-]*(\d+)", name)
    if match:
        name = name[: match.start()] + name[match.end() :]
    # Some buyers leave a trailing dash before the original file extension.
    return re.sub(r"[ _-]+(?=\.)", "", name), int(match[1]) if match else 0


def download_documents(page_url, folder, headers, report=print):
    """Download the selected attachments from one buyer page.

    Yields (document kind, saved path) for every file written. A JSON manifest
    is written next to the documents recording every listed attachment, its
    status and the reason for anything skipped. Later coverage checks and the
    briefing report read this manifest.
    """
    page = requests.get(page_url, headers=headers, timeout=30)
    check_verification(page)
    page.raise_for_status()
    if unpublished(page.content):
        report(UNPUBLISHED)
        return
    parser = AttachmentRows()
    parser.feed(page.text)

    folder.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(page_url.encode()).hexdigest()[:12]
    manifest = folder / f"attachments-{key}.json"
    entries = []

    # First pass: find the highest revision number for each filename stem, so
    # older revisions can be skipped in the second pass.
    names = Counter(row["name"].strip().casefold() for row in parser.rows)
    latest = {}
    for filename in names:
        stem, revision = revision_info(filename)
        latest[stem] = max(latest.get(stem, 0), revision)

    visited = set()
    for row in parser.rows:
        name = row["name"].strip()
        url = urljoin(page_url, row["href"])

        # The page sometimes lists the same attachment twice.
        if url in visited and row["href"]:
            continue
        visited.add(url)
        entry = dict(name=name, url=url, status="review")
        entries.append(entry)
        parts = urlsplit(url)

        # The listing may publish a SHA-256 checksum; keep it for verification.
        checksum = re.search(r"SHA-256:\s*([a-f0-9]{64})", row["text"], re.I)
        if checksum:
            entry["sha256"] = checksum[1].lower()

        if (parts.scheme, parts.netloc, parts.path) != (
            "https",
            urlsplit(page_url).netloc,
            "/allegati/open.php",
        ):
            entry["reason"] = "No recognized public attachment link"
        elif not name or name in (".", "..") or Path(name).name != name or len(name.encode()) > 230:
            entry["reason"] = "Missing or invalid attachment filename"
        else:
            kind, decision, reason, package = _classify_attachment(name)
            primary = kind in DOCUMENT_TYPES
            stem, revision = revision_info(name)
            newer = latest[stem] > revision
            entry["older_revision"] = newer

            # Skip superseded revisions and documents that are not bid-related.
            if newer or decision != "selected":
                entry.update(
                    status="skipped" if newer else decision, reason="Earlier revision" if newer else reason
                )
                if entry["status"] == "review":
                    report(f"Needs review: {name}")
                continue

            # Primary documents go directly in the tender folder; extras go in
            # an attachments/ subfolder keyed by URL hash.
            target = (
                folder
                if primary and not newer and names[name.casefold()] == 1
                else folder / "attachments" / hashlib.sha256(url.encode()).hexdigest()[:16]
            )
            try:
                if package:
                    for path in _package_files(entry, row["text"], target, folder, headers, report):
                        yield kind, path
                    continue
                dest = save_attachment(name, url, row["text"], target, headers)
                entry.update(status="saved", path=str(dest))
                yield kind, dest
            except (
                ValueError,
                RuntimeError,
                requests.RequestException,
                OSError,
                subprocess.SubprocessError,
                zipfile.BadZipFile,
            ) as exc:
                entry["reason"] = str(exc)
        if entry["status"] != "saved":
            report(f"Needs review: {name}: {entry['reason']}")

    _write_manifest(manifest, page_url, entries, report)


def _classify_attachment(name):
    """Identify primary bid documents and archives worth opening."""
    kind = next(
        (kind for kind, pattern in DOCUMENT_TYPES.items() if re.search(pattern, name, re.I)),
        "Buyer attachment",
    )
    decision, reason = selection(name)
    filename = name.lower().removesuffix(".p7m")
    package = filename.endswith(".zip") and (decision == "selected" or bool(PACKAGE.search(filename)))
    if package:
        decision = "selected"
    elif filename.endswith((".zip", ".rar", ".7z")) and decision != "skipped":
        decision, reason = "review", "Check individual documents inside buyer archive"
    return kind, decision, reason, package


def _package_files(entry, details, target, folder, headers, report):
    """Yield the useful files of a buyer's ZIP package. It is only downloaded again when it changed."""
    name, url = entry["name"], entry["url"]
    # Extract only relevant files from the buyer's ZIP package.
    key = hashlib.sha256(url.encode()).hexdigest()[:16]
    entry["files"] = []
    with TemporaryDirectory(dir=folder) as tmp:
        source = target / name
        if (
            name.lower().endswith(".p7m")
            or "sha256" not in entry
            or not source.is_file()
            or hashlib.sha256(source.read_bytes()).hexdigest() != entry["sha256"]
        ):
            source = save_attachment(name, url, details, Path(tmp), headers)
        with zipfile.ZipFile(source) as bundle:
            entry["member_names"] = {}
            for path in extract_selected(bundle, folder, key, report, member_names=entry["member_names"]):
                entry["files"].append(str(path))
                yield path
    if not entry["files"]:
        raise ValueError("No usable bidding documents in ZIP")
    entry.update(status="saved")


def _write_manifest(manifest, page_url, entries, report):
    """Write down every listed file, with what happened to it."""
    # Write the manifest atomically through a temporary file.
    saved = sum(e["status"] == "saved" for e in entries)
    temp = manifest.with_suffix("." + uuid4().hex + ".tmp")
    temp.write_text(
        json.dumps(
            dict(page=page_url, listed=len(entries), saved=saved, attachments=entries),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    temp.replace(manifest)
    report(f"Buyer listing: {saved}/{len(entries)} attachments saved ({manifest})")


def check_verification(response):
    """Reject a portal response that is really an anti-bot page."""
    if b"<title>human verification</title>" in response.content[:8192].lower():
        raise VerificationRequired("Buyer site requests human verification")


def save_attachment(name, url, details, folder, headers):
    """Download, verify and save one attachment; return the readable path.

    Signed .p7m envelopes are unpacked with OpenSSL and the inner document is
    kept. PDF/DOCX contents are sanity-checked before being moved into place.
    """
    checksum = re.search(r"SHA-256:\s*([a-f0-9]{64})", details, re.I)
    source_path = folder / name
    readable = source_path.with_suffix("") if source_path.suffix.lower() == ".p7m" else source_path

    # Skip a re-download when a verified copy already exists.
    if checksum and source_path.is_file() and readable.is_file():
        if hashlib.sha256(source_path.read_bytes()).hexdigest() == checksum[1].lower():
            return readable

    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        source = Path(tmp) / name
        # Stream the download so large files do not sit in memory.
        with requests.get(url, headers=headers, timeout=45, stream=True) as response:
            response.raise_for_status()
            digest = hashlib.sha256()
            with source.open("wb") as out:
                for chunk in response.iter_content(65536):
                    if out.tell() + len(chunk) > 100_000_000:
                        raise ValueError("File exceeds 100 MB per attachment")
                    # The first chunk should not be an HTML error page.
                    if not out.tell() and b"<html" in chunk[:2048].lower():
                        raise ValueError("Buyer returned an HTML page instead of the attachment")
                    out.write(chunk)
                    digest.update(chunk)
            if source.stat().st_size == 0 or (checksum and digest.hexdigest() != checksum[1].lower()):
                raise ValueError("Empty file or buyer checksum mismatch")

        # .p7m is a CMS envelope around the real PDF/DOCX.
        document = source
        if source.suffix.lower() == ".p7m":
            document = source.with_suffix("")
            subprocess.run(
                [
                    "openssl",
                    "cms",
                    "-verify",
                    "-binary",
                    "-noverify",
                    "-inform",
                    "DER",
                    "-in",
                    str(source),
                    "-out",
                    str(document),
                ],
                check=True,
                capture_output=True,
            )

        # Validate the file before accepting it.
        if document.suffix.lower() == ".docx":
            with zipfile.ZipFile(document) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("Attachment is not a Word document")
        elif document.suffix.lower() == ".pdf" and not document.read_bytes().startswith(b"%PDF-"):
            raise ValueError("Attachment does not contain a PDF")

        # Keep the signed envelope next to the readable document.
        if document != source:
            source.replace(folder / source.name)
        dest = folder / document.name
        document.replace(dest)
    return dest
