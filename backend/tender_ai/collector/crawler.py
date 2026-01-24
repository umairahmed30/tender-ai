"""Resolve public tender links to relevant PDFs without crawling whole portals.

Given the buyer link stored in a TED notice, this module follows only the
links that look like tender documents (bounded depth, size and host checks),
downloads selected files, and records an attachment manifest. It also knows
how to resolve directory-style portals (EmPULIA, Consip, Sintel) to the
specific tender page.
"""

import hashlib
import ipaddress
import json
import re
import socket
import subprocess
import time
import zipfile
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote, unquote, urldefrag, urljoin, urlsplit

import requests
from urllib3.exceptions import ProtocolError

from tender_ai.collector import site_rules
from tender_ai.collector.file_choice import PACKAGE, UNPUBLISHED, extract_selected, selection, unpublished
from tender_ai.collector.portals import aflink, lazio, sintel
from tender_ai.collector.start_pages import (
    directory_section,
    is_directory,
    resolve,
    resolve_consip,
    resolve_empulia,
)

# Link text that opens a sub-page listing the formal tender documents.
DOCUMENT_LIST = re.compile(
    r"documentazione.di.gara|documenti.di.gara|tender.documents|procurement.documents", re.I
)
# AFLink portals open every file with this script. Its value holds the name,
# type, size, an ID, the SHA-256 checksum and the date, separated by stars.
ATTACHMENT_SCRIPT = re.compile(
    r"window\.open\(\s*'([^']+/DisplayAttach\.ASP\?[^']*TECHVALUE=)'\s*\+\s*"
    r"escape\('((?:[^'\\]|\\.)*)'\)\s*\+\s*'(&FORMAT=[^']*)'",
    re.I,
)
ATTACHMENT_LINK = re.compile(r"/DisplayAttach\.ASP\?.*?TECHVALUE=([^&]+)", re.I)


class Links(HTMLParser):
    """Collect candidate links, download buttons and checksums from a page.

    `items` is a list of (href, label) pairs. `downloads` maps JavaScript-style
    download buttons to the real filename, and `checksums` stores SHA-256
    values published next to those buttons.
    """

    def __init__(self):
        super().__init__()
        self.items = []
        self.anchor = None
        self.row = None
        self.downloads = {}
        self.checksums = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        # Attachment tables on some portals mark rows with this class.
        if tag == "tr" and "searchable_docatt_all_tr" in (attrs.get("class") or "").split():
            self.row = []
        if tag == "a":
            href = attrs.get("href") or ""
            self.anchor = [href, attrs.get("title") or ""]
            # Some portals put the filename in the surrounding table row.
            if self.row and re.match(r"/fs_public_action\?do=download_document(_attachment)?&", href):
                self.anchor[1] = " ".join(self.row)
                self.downloads[href] = self.row[-2] if len(self.row) >= 3 else self.row[-1]
            elif match := ATTACHMENT_LINK.search(href):
                self._describe(href, unquote(match[1]))
        if tag == "label" and "Attach_label" in (attrs.get("class") or "").split():
            # Build the real download URL from the button's JavaScript arguments
            # instead of executing JavaScript in a browser.
            match = ATTACHMENT_SCRIPT.search(attrs.get("onclick") or "")
            if match:
                value = re.sub(r"\\(.)", r"\1", match[2])
                # A row without a file has an empty value.
                if value:
                    href = match[1] + quote(value, safe="@*_+-./") + match[3]
                    self.items.append((href, self._describe(href, value)))
            elif "Report/CSV_LOTTI.asp" in (attrs.get("onclick") or ""):
                # This button needs a separate portal action; flag for review.
                self.items.append(("", "Lot spreadsheet requires a separate portal action"))
            else:
                self.items.append(("", "Unrecognized attachment button"))

    def _describe(self, href, value):
        """Keep the file name and checksum that an AFLink portal gives with a file."""
        name = self.downloads[href] = value.split("*", 1)[0]
        if checksum := re.search(r"\*SHA256\*([0-9a-f]{64})\*", value, re.I):
            self.checksums[href] = checksum[1].lower()
        return name

    def handle_data(self, text):
        if self.row is not None and text.strip():
            self.row.append(text.strip())
        if self.anchor:
            self.anchor[1] += " " + text

    def handle_endtag(self, tag):
        if tag == "tr":
            self.row = None
        if tag == "a" and self.anchor:
            self.items.append(self.anchor)
            self.anchor = None


# Sites that answered "too many requests", with the time their next request may start.
_BUSY = {}
BUSY_INTERVAL = 4
MAX_WAIT = 120
# A site that goes on complaining is visited more and more slowly, up to this many seconds between two requests.
MAX_INTERVAL = 8
_SLOWED = {}
# Seconds to leave a site alone after it hung up.
HUNG_UP_WAIT = 30
# After this many visits in a row that ended so, the site is left alone like one that does not answer.
HANG_UPS = 5
_HUNG_UP = {}
# Web ports. Two buyers' portals use 442 and 9191. Private addresses stay closed on every port.
PORTS = (None, 80, 442, 443, 9191)
# Seconds between two visits that a site asks for in its robots.txt.
_PACE = {}
# Some portals put the time of the upload in the address of a file. Another version gets another address.
UPLOADED = re.compile(r"/20\d{12}-[^/]+$")
# Hosts that did not answer. Waiting for them again for every tender would take hours.
_SILENT = {}
SILENT_TIME = 1800
# One very slow site must not hold up the whole update. The next visit goes on with the other files.
TIME_LIMIT = 300


class Unreachable(requests.ConnectionError):
    """The site does not answer. Many Italian public sites only answer visitors in Italy or the EU."""


def provider(host):
    """Group the buyers hosted by one provider, such as *.acquistitelematici.it."""
    name = ".".join(host.lower().split(".")[-2:])
    return "lombardia.it" if name == "ariaspa.it" else name  # ARIA runs Sintel.


def _wait_seconds(response):
    """Read how long the site asks us to wait. Without a usable answer, wait 30 seconds."""
    value = response.headers.get("Retry-After", "")
    return max(1, int(value)) if value.isdigit() else 30


def _slow_down(site, wait):
    """Leave a site alone for some seconds, and wait longer between requests from then on."""
    _SLOWED[site] = min(MAX_INTERVAL, _SLOWED[site] * 2) if site in _SLOWED else BUSY_INTERVAL
    _BUSY[site] = time.monotonic() + min(wait, MAX_WAIT)


@contextmanager
def public_get(session, url, headers):
    """GET a public URL with basic SSRF protection and manual redirects.

    Only http(s), a few web ports and globally routable hosts are allowed, so a
    malicious document link cannot make the scraper read internal services.
    Redirects are followed manually up to five times. A site that reports too
    many requests gets the pause it asks for, and slower requests afterwards.
    So does a site that hangs up without an answer.
    """
    redirects = retries = 0
    hung_up = False
    while redirects < 5:
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.port not in PORTS
        ):
            raise ValueError("Invalid public document URL")
        failures, last = _SILENT.get(parts.hostname, (0, 0))
        if failures >= 2 and time.monotonic() - last < SILENT_TIME:
            raise Unreachable(f"{parts.hostname} does not answer from this computer")
        addresses = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError("Document host is not public")
        site = provider(parts.hostname)
        if site in _BUSY:
            time.sleep(max(0, _BUSY[site] - time.monotonic()))
            _BUSY[site] = time.monotonic() + max(_SLOWED.get(site, BUSY_INTERVAL), _PACE.get(site, 0))
        elif site in _PACE:
            _BUSY[site] = time.monotonic() + _PACE[site]
        try:
            reply = session.get(url, headers=headers, timeout=(4, 18), stream=True, allow_redirects=False)
        except requests.ConnectTimeout as exc:
            _SILENT[parts.hostname] = (failures + 1, time.monotonic())
            raise Unreachable(f"{parts.hostname} does not answer from this computer") from exc
        except requests.ConnectionError as exc:
            if not (exc.args and isinstance(exc.args[0], ProtocolError)):
                raise
            _slow_down(site, HUNG_UP_WAIT)
            if hung_up:
                _HUNG_UP[parts.hostname] = _HUNG_UP.get(parts.hostname, 0) + 1
                if _HUNG_UP[parts.hostname] >= HANG_UPS:
                    _SILENT[parts.hostname] = (2, time.monotonic())
                raise
            hung_up = True
            continue
        _SILENT.pop(parts.hostname, None)
        _HUNG_UP.pop(parts.hostname, None)
        with reply as response:
            if response.status_code == 429:
                wait = _wait_seconds(response)
                _slow_down(site, wait)
                if retries < 2 and wait <= MAX_WAIT:
                    retries += 1
                    continue
            if response.is_redirect:
                redirects += 1
                url = urljoin(url, response.headers["Location"])
                continue
            response.raise_for_status()
            yield response
            return
    raise ValueError("Too many redirects")


def discover(url, folder, headers, report, notice=None):
    """Find and download the relevant documents linked from a buyer page.

    Yields each saved path. `report` receives human-readable progress and
    review notes. `notice` is the raw TED notice used to disambiguate
    directory portals that only have a generic homepage link.
    """
    with requests.Session() as session:
        discovery = BuyerDiscovery(folder, headers, report, notice, session, url)
        yield from discovery.crawl(url)


class RefusedByRules(ValueError):
    """The site's robots.txt closes this page for automated tools."""


class BuyerDiscovery:
    """Keep the queue and attachment inventory separate for each buyer page."""

    def __init__(self, folder, headers, report, notice, session, url):
        self.folder = folder
        self.headers = headers
        self.report = report
        self.notice = notice
        self.session = session
        # Breadth-first queue of (url, depth); depth limits how far we follow links.
        self.queue = [(url, 0)]
        self.seen = set()
        self.listed = {}  # Every file that the buyer names, with what happened to it.
        self.saved_links = {}  # Address of each file that is saved, and where.
        self.review = []  # What a person has to look at.
        self.labels = {}  # The words of the link, which often say more than the file name.
        self.filenames = {}  # The real file name, when the address has none.
        self.submissions = {}  # Files that come from a form button instead of a link.
        self.extracted_files = {}  # Checksums of unpacked files, so none is saved twice.
        self.stop = float("inf")
        self.inventory_key = hashlib.sha256(url.encode()).hexdigest()[:12]

    def crawl(self, url):
        """Visit the buyer pages and record what was saved or needs review."""
        try:
            # ARIA's own website is never opened, because its tenders are on Sintel.
            self._check_rules(sintel.SEARCH if sintel.is_directory(url) else url)
            if not self._resolve_start(url):
                return
        except RefusedByRules as exc:
            self.report(f"Needs review: {exc}")
            return
        # Bounded crawl: at most ~16 pages, increasing slightly with the number
        # of discovered attachments, so we never mirror an entire portal.
        self.stop = time.monotonic() + TIME_LIMIT
        while (
            self.queue and len(self.seen) < 16 + min(len(self.listed), 150) and time.monotonic() < self.stop
        ):
            link, depth = self.queue.pop(0)
            if link in self.seen:
                continue
            self.seen.add(link)
            try:
                self._check_rules(link)
                yield from self._fetch(link, depth)
            except (
                ValueError,
                OSError,
                requests.RequestException,
                zipfile.BadZipFile,
                RuntimeError,
                subprocess.TimeoutExpired,
            ) as exc:
                if link in self.listed:
                    self.listed[link]["reason"] = str(exc)
                self.report(f"Needs review: {link}: {exc}")
        if self.queue:
            self.report("Needs review: link or time limit reached; remaining attachments need review")
        self._write_manifest(url)

    def _resolve_start(self, url):
        """Find the page of this tender when the notice only links to a portal's start page.

        Returns False when no page certainly belongs to the tender.
        """
        source = urlsplit(url)

        # Some TED links point at a portal homepage, not the tender itself.
        # Resolve those to the specific tender page before following links.
        if source.hostname == "www.empulia.it" and source.path.lower().endswith("/home.aspx"):
            matched = resolve_empulia(self.session, self.notice or {}, self.headers, public_get)
            if not matched:
                self.report("Needs review: no unique EmPULIA match for buyer, subject and deadline")
                return False
            self.report(f"Matched EmPULIA tender: {matched}")
            self.queue = [(matched, 0)]
        elif source.hostname == "www.acquistinretepa.it":
            matched = resolve_consip(self.session, self.notice or {}, self.headers, public_get)
            if matched:
                self.report(f"Matched Consip tender: {matched}")
                self.queue = [(matched, 0)]
        elif sintel.is_directory(url):
            matched = sintel.saved_detail(self.folder / f"attachments-{self.inventory_key}.json")
            if not matched:
                matched = sintel.search(self.session, self.notice, self.headers, public_get)
            if not matched:
                self.report("Needs review: no unique Sintel match for title, buyer and deadline")
                return False
            self.queue = [(matched, 0)]
        elif key := lazio.tender_key(url):
            return self._queue_lazio(key)
        elif aflink.tender_key(url):
            return self._queue_aflink(url)
        elif match := re.fullmatch(r"/admin\d+(/tender/\d+)(?:/.*)?", source.path):
            # Some buyers publish the address of their own editing screen.
            self.queue = [(urljoin(url, match[1]), 0)]
        return True

    def _check_rules(self, url):
        """Stop before a page that the site's robots.txt closes, and keep the pace it asks for."""
        if reason := site_rules.refusal(self.session, url, self.headers, public_get):
            raise RefusedByRules(reason)
        if wait := site_rules.pause(self.session, url, self.headers, public_get):
            _PACE[provider(urlsplit(url).hostname)] = wait

    def _check_time(self):
        """Stop a download that only trickles in."""
        if time.monotonic() > self.stop:
            raise ValueError("The site is too slow")

    def _queue_aflink(self, url):
        """Read the tender from the portal's data feed. Older portals answer with a normal page."""
        page = aflink.fetch_page(self.session, url, self.headers, public_get)
        if page is None:
            return True
        self.seen.add(url)
        parser = Links()
        parser.feed(page)
        self._queue_links(parser, url, urlsplit(url), False, 0, url)
        if not parser.downloads:
            self.report("Needs review: the buyer has not added files to this tender page yet")
        return True

    def _queue_lazio(self, key):
        """Plan the downloads from the file list of the Lazio portal."""
        try:
            files = lazio.fetch_attachments(self.session, key, self.headers)
        except (ValueError, requests.RequestException) as exc:
            self.report(f"Needs review: could not read the Lazio attachment feed: {exc}")
            return False
        self.queue = []
        for name, target, checksum in files:
            decision, reason = selection(name)
            if decision == "review" and name.lower().endswith(".zip"):
                decision = "selected"
            entry = dict(name=name, url=target, status=decision, reason=reason, sha256=checksum)
            self.listed[target] = entry
            if decision == "selected":
                entry.update(status="review", reason="Download pending")
                self.labels[target] = self.filenames[target] = name
                self.queue.append((target, 1))
        if not files:
            self.report("Needs review: no attachments in the Lazio feed")
        return True

    def _fetch(self, link, depth):
        """Open one address and yield the files it gives.

        The cheapest way comes first: a saved copy that is still right, then a question to the server whether it
        changed, and only then a download. A web page is searched for more links instead.
        """
        # Download cache: one deterministic filename per URL plus metadata
        # used for conditional requests (ETag/Last-Modified).
        key = hashlib.sha256(link.encode()).hexdigest()[:16]
        dest = self.folder / f"buyer-{key}.pdf"
        meta = dest.with_suffix(".json")
        request_headers = dict(self.headers)
        cached = dest if dest.exists() else dest.with_suffix(".docx")
        for candidate in sorted(self.folder.glob(f"buyer-{key}.*")):
            if not cached.exists() and candidate.suffix != ".json":
                cached = candidate
        expected = self.listed.get(link, {}).get("sha256")
        # A matching checksum proves the cached copy is still current.
        if expected and cached.is_file() and hashlib.sha256(cached.read_bytes()).hexdigest() == expected:
            self.listed[link].update(status="saved", path=str(cached))
            self.saved_links[link] = str(cached)
            yield cached
            return

        if (
            not expected
            and link not in self.submissions
            and cached.is_file()
            and UPLOADED.search(urlsplit(link).path)
        ):
            self.report(f"Unchanged document: {link}")
            if link in self.listed:
                self.listed[link].update(status="saved", path=str(cached))
            self.saved_links[link] = str(cached)
            yield cached
            return

        # Packages and signed files differ from their saved contents, so compare
        # the published checksum with the one recorded at download time.
        if expected and (files := self._recorded_files(meta, expected)):
            self.listed[link].update(status="saved", files=[str(path) for path in files])
            self.saved_links[link] = str(files[0])
            yield from files
            return

        # Otherwise ask the server whether the cached copy changed.
        if (
            link not in self.submissions
            and not expected
            and cached.exists()
            and meta.exists()
            and selection(self.labels.get(link, "") + " " + unquote(urlsplit(link).path.split("/")[-1]))[0]
            == "selected"
        ):
            try:
                info = json.loads(meta.read_text())
            except (ValueError, OSError):
                info = {}
            if info.get("etag"):
                request_headers["If-None-Match"] = info["etag"]
            elif info.get("modified"):
                request_headers["If-Modified-Since"] = info["modified"]
        parts = urlsplit(link)
        # Some portals expose the document tab through an AJAX endpoint.
        public_tab = re.fullmatch(r"/tender-docs/\d+", parts.path)
        if public_tab:
            request_headers["X-Requested-With"] = "XMLHttpRequest"
        # Sintel attachments must be fetched by posting the portal form.
        if link in self.submissions:
            request = self.session.post(
                sintel.DETAIL,
                data=self.submissions[link],
                headers=self.headers,
                timeout=(6, 45),
                stream=True,
                allow_redirects=False,
            )
        else:
            request = public_get(self.session, link, request_headers)
        with request as response:
            if link in self.submissions:
                response.raise_for_status()
                if response.is_redirect:
                    raise ValueError("Sintel attachment redirected")

            # 304: cached copy is still valid.
            if response.status_code == 304 and cached.is_file():
                self.report(f"Unchanged document: {link}")
                if link in self.listed:
                    self.listed[link].update(status="saved", path=str(cached))
                self.saved_links[link] = str(cached)
                yield cached
                return

            # Sniff the first chunk to distinguish files from HTML pages.
            chunks = response.iter_content(16384)
            first = next(chunks, b"")
            if response.status_code == 202 and not first:
                self.report(f"Needs review: the site requires a browser check: {link}")
                return
            signed = ".pdf.p7m" in unquote(link + response.headers.get("Content-Disposition", "")).lower()
            archive = first.startswith(b"PK\x03\x04")
            listed_file = link in self.listed
            if first.startswith(b"%PDF-") or archive or signed or listed_file:
                files = []
                for path in self._save_file(link, dest, response, first, chunks, signed, archive):
                    files.append(path)
                    yield path
                self._record_files(link, meta, files)
                return
            self._read_page(link, depth, public_tab, response, first, chunks)

    @staticmethod
    def _recorded_files(meta, checksum):
        """Return the files saved from a package, if it is still the same package."""
        try:
            info = json.loads(meta.read_text())
            files = [Path(path) for path in info["files"]]
        except (OSError, ValueError, KeyError, TypeError):
            return []
        return files if info.get("sha256") == checksum and all(path.is_file() for path in files) else []

    def _record_files(self, link, meta, files):
        """Remember which files came from a download with a published checksum."""
        checksum = self.listed.get(link, {}).get("sha256")
        if not checksum or not files:
            return
        try:
            info = json.loads(meta.read_text())
        except (OSError, ValueError):
            info = {"url": link}
        info.update(sha256=checksum, files=[str(path) for path in files])
        meta.write_text(json.dumps(info))

    def _save_file(self, link, dest, response, first, chunks, signed, archive):
        """Check, download and save one file. Nothing half-finished ever gets the final name."""
        listed_file = link in self.listed
        meta = dest.with_suffix(".json")
        if (
            not first
            or b"<html" in first[:2048].lower()
            or "text/html" in response.headers.get("Content-Type", "").lower()
        ):
            raise ValueError("Attachment link returned an empty or HTML response")

        # Decide from the portal label, URL and filename.
        filename = unquote(urlsplit(response.url).path.split("/")[-1])
        description = " ".join(
            (self.labels.get(link, ""), filename, response.headers.get("Content-Disposition", ""))
        )
        decision, reason = selection(description)
        if decision != "selected" and not archive:
            self.report(f"{'Needs review' if decision == 'review' else 'Skipped'}: {link}: {reason}")
            return

        # Stream the download to a temporary file (size capped).
        self.folder.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.folder, delete=False) as out:
            tmp = Path(out.name)
        try:
            with tmp.open("wb") as out:
                out.write(first)
                for chunk in chunks:
                    if out.tell() + len(chunk) > 50_000_000:
                        raise ValueError("PDF exceeds 50 MB")
                    self._check_time()
                    out.write(chunk)

            # Verify against the buyer's published checksum.
            if listed_file and self.listed[link].get("sha256"):
                if hashlib.sha256(tmp.read_bytes()).hexdigest() != self.listed[link]["sha256"]:
                    raise ValueError("Buyer checksum mismatch")

            # ZIP: either a single Office document or a package
            # of tender files. Nested packages are filtered.
            if archive:
                yield from self._save_archive(tmp, link, dest, response, decision, reason)
                return

            # Signed .p7m: verify and keep the inner PDF.
            if signed and not first.startswith(b"%PDF-"):
                result = subprocess.run(
                    ["openssl", "cms", "-verify", "-noverify", "-binary", "-inform", "DER", "-in", str(tmp)],
                    capture_output=True,
                    timeout=30,
                )
                if result.returncode or not result.stdout.startswith(b"%PDF-"):
                    raise ValueError("Signed file did not contain a verified PDF")
                tmp.write_bytes(result.stdout)

            # A listed file may be a .docx/.xlsx that does not
            # start with the ZIP signature after all (or an
            # unsupported extension); preserve a safe suffix.
            if listed_file and not signed and not first.startswith(b"%PDF-"):
                if self.filenames.get(link, "").lower().endswith((".pdf", ".docx", ".xlsx")):
                    raise ValueError("Unexpected attachment format")
                extension = Path(self.filenames.get(link, unquote(urlsplit(link).path))).suffix.lower()
                dest = dest.with_suffix(extension if re.fullmatch(r"\.[a-z0-9]{1,8}", extension) else ".bin")
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)
        meta.write_text(
            json.dumps(
                dict(
                    url=link,
                    etag=response.headers.get("ETag"),
                    modified=response.headers.get("Last-Modified"),
                )
            )
        )
        self.report(f"Saved buyer document from {link}")
        if listed_file:
            self.listed[link].update(status="saved", path=str(dest))
        self.saved_links[link] = str(dest)
        yield dest

    def _save_archive(self, tmp, link, dest, response, decision, reason):
        """Save an Office file, which is a ZIP inside, or unpack the useful files of a real ZIP."""
        listed_file = link in self.listed
        meta = dest.with_suffix(".json")
        key = dest.stem.removeprefix("buyer-")
        with zipfile.ZipFile(tmp) as bundle:
            office = next(
                (
                    ext
                    for marker, ext in (("word/document.xml", ".docx"), ("xl/workbook.xml", ".xlsx"))
                    if marker in bundle.namelist()
                ),
                None,
            )
            if "mimetype" in bundle.namelist() and "content.xml" in bundle.namelist():
                if bundle.getinfo("mimetype").file_size < 128:
                    office = {
                        b"application/vnd.oasis.opendocument.text": ".odt",
                        b"application/vnd.oasis.opendocument.spreadsheet": ".ods",
                    }.get(bundle.read("mimetype"), office)
            if office:
                # A bare .docx/.xlsx/.odt disguised as a ZIP.
                if decision != "selected":
                    self.report(f"Needs review: {link}: {reason}")
                    return
                word = dest.with_suffix(office)
                tmp.replace(word)
                meta.write_text(
                    json.dumps(
                        dict(
                            url=link,
                            etag=response.headers.get("ETag"),
                            modified=response.headers.get("Last-Modified"),
                        )
                    )
                )
                self.report(f"Saved application document from {link}")
                if listed_file:
                    self.listed[link].update(status="saved", path=str(word))
                self.saved_links[link] = str(word)
                yield word
                return

            # A real tender package: extract only relevant members.
            extracted = []

            def report_member(message):
                if listed_file and message.startswith("Needs review:"):
                    self.listed[link].setdefault("review_members", []).append(message)
                self.report(message)

            member_names = {}
            if listed_file:
                self.listed[link]["member_names"] = member_names
            for path in extract_selected(
                bundle, self.folder, key, report_member, self.extracted_files, member_names
            ):
                extracted.append(str(path))
                yield path
            if not extracted:
                raise ValueError("No usable bidding documents in ZIP")
            if listed_file:
                self.listed[link].update(status="saved", files=extracted)
                self.listed[link].pop("reason", None)

    def _read_page(self, link, depth, public_tab, response, first, chunks):
        """Search a web page for documents and for links worth following."""
        # Not a file: treat it as a page and look for document links.
        if depth >= 2 or not (
            public_tab
            or "html" in response.headers.get("Content-Type", "").lower()
            or b"<html" in first.lower()
        ):
            return
        body = bytearray(first)
        for chunk in chunks:
            if len(body) + len(chunk) > 2_000_000:
                raise ValueError("Buyer page exceeds 2 MB")
            self._check_time()
            body.extend(chunk)
        if unpublished(body):
            self.report(UNPUBLISHED)
            return
        if b"<title>human verification</title>" in body.lower():
            self.report(f"Needs review: human verification required: {link}")
            return

        # A homepage link needs directory matching to find the tender.
        parts = urlsplit(response.url)
        if is_directory(parts):
            matched = resolve(
                self.session,
                response.url,
                self.notice,
                self.headers,
                public_get,
                body.decode("utf-8", errors="replace"),
            )
            if matched:
                self.report(f"Matched buyer directory entry: {matched}")
                self.queue.append((matched, 0))
            else:
                self.report(f"Needs review: no confirmed tender on buyer homepage: {link}")
            return

        parser = Links()
        markup = body.decode(response.encoding or "utf-8", errors="replace")
        # The public document tab may wrap its HTML in JSON.
        if public_tab and markup.lstrip().startswith("{"):
            markup = json.loads(markup).get("html", "")

        # Sintel exposes attachments as form buttons, not plain links.
        if link.startswith(sintel.DETAIL + "?id="):
            self._queue_sintel(link, markup, depth)
            return
        directory = (parts.hostname, parts.path.rstrip("/"))
        if directory in {
            ("www.polimi.it", "/imprese/bandi-per-le-imprese/bandi-di-gara"),
            ("www.ags.vr.it", "/avvisi-e-bandi"),
        }:
            section = directory_section(parts.hostname, markup, self.notice)
            if not section:
                self.report(f"Needs review: no unique tender on {link}")
                return
            if parts.hostname == "www.polimi.it":
                self.queue.append((urljoin(response.url, section), 0))
                return
            markup = section

        # Normal HTML page: classify every candidate attachment.
        parser.feed(markup)
        if parts.hostname == "www.provincia.treviso.it" and "/bandi-sua/" in parts.path:
            # The surrounding site menu includes unrelated planning and hiring documents.
            attachments = {
                href: label.strip()
                for href, label in parser.items
                if "collection=bando_sua_allegati_" in href
                and urlsplit(urljoin(response.url, href)).netloc == parts.netloc
            }
            plain = {
                name.casefold().replace(".pdf", "pdf")
                for name in attachments.values()
                if name.lower().endswith(".pdf")
            }
            parser.downloads = {}
            for href, name in attachments.items():
                base = name.casefold().removesuffix(".p7m").replace(".pdf", "pdf")
                if not (name.lower().endswith(".p7m") and base in plain):
                    parser.downloads[href] = name
            parser.items = list(parser.downloads.items())
        if parts.hostname == "www.consip.it":
            # Keep existing readable file paths when the signed copy has identical contents.
            parser.items.sort(key=lambda item: "/documentazione_firmata/" in item[0])
        self._queue_links(parser, response.url, parts, public_tab, depth, link)

    def _queue_sintel(self, link, markup, depth):
        """Plan the downloads of a Sintel page, where each file is a form button."""
        if not sintel.confirms_detail(markup, self.notice):
            self.report(f"Needs review: Sintel page identity mismatch at {link}")
            return
        self.report(f"Matched Sintel tender: {link}")
        forms = sintel.Forms()
        forms.feed(markup)
        if not forms.buttons:
            self.report("Needs review: no public Sintel attachment buttons")
        for name, fields, button in forms.buttons:
            target = link + "#" + quote(name, safe="")
            if target in self.listed:
                target += "-" + button
            decision, reason = selection(name)
            # Every file here belongs to the tender, and a ZIP is sorted once it is opened.
            if decision == "review" and name.lower().endswith(".zip"):
                decision = "selected"
            entry = dict(name=name, url=link, status=decision, reason=reason)
            self.listed[target] = entry
            if decision == "selected":
                entry.update(status="review", reason="Download pending")
                self.submissions[target] = fields + [(button, button)]
                self.labels[target] = self.filenames[target] = name
                self.queue.append((target, depth + 1))

    def _queue_links(self, parser, base, parts, public_tab, depth, link):
        """Decide for each link of a page: download it, follow it, leave it to a person or ignore it."""
        for href, label in parser.items:
            if parts.hostname == "www.polimi.it" and not urlsplit(href).path.startswith("/fileadmin/"):
                continue
            if parts.hostname == "www.consip.it" and not href.startswith("/sites/default/files/bandi/"):
                continue
            if not href:
                if label in (
                    "Unrecognized attachment button",
                    "Lot spreadsheet requires a separate portal action",
                ):
                    self.review.append(label)
                    self.report(f"Needs review: {label} on {link}")
                continue
            target = urldefrag(urljoin(base, href)).url
            if urlsplit(target).scheme not in ("http", "https"):
                continue

            # Files exposed by the portal's document tab are trusted
            # even when their URL has no useful filename.
            listed_file = (
                public_tab
                and urlsplit(target).netloc == parts.netloc
                and urlsplit(target).path.startswith(
                    ("/tender/moduli/", "/tender/documenti/", "/uploads/tender/")
                )
            )
            name = unquote(urlsplit(target).path.split("/")[-1])
            # TuttoGare sites link this platform manual from every page.
            if name == "norme_tecniche.php":
                continue

            # JavaScript download buttons: use the label from the page.
            if href in parser.downloads:
                # Portals such as EmPULIA and SoReSa keep their files on a second host of their own.
                same_provider = provider(urlsplit(target).hostname or "") == provider(parts.hostname)
                if urlsplit(target).netloc != parts.netloc and not (
                    same_provider and href in parser.checksums
                ):
                    self.report(f"Needs review: external attachment button on {link}")
                    continue
                listed_file = True
                name = parser.downloads[href]
                self.filenames[target] = name

            # Classify and decide whether to enqueue and download.
            decision, reason = selection(name + " " + label)
            document_list = (
                depth == 0 and DOCUMENT_LIST.search(label) and urlsplit(target).hostname == parts.hostname
            )
            package = PACKAGE.search(label + " " + name) and name.lower().endswith(".zip")
            attachment = listed_file or re.search(r"\.(pdf|p7m|docx?|xlsx?|rtf|zip|xml)$", name, re.I)
            if attachment:
                entry = self.listed.setdefault(target, dict(name=name or label, url=target, status="review"))
                if href in parser.checksums:
                    entry["sha256"] = parser.checksums[href]
                if decision != "selected" and not package:
                    if entry["status"] == "review" and target not in self.saved_links:
                        entry.update(status=decision, reason=reason)
                    continue
                entry.update(status="review", reason="Download pending")
                if target in self.saved_links:
                    entry.update(status="saved", path=self.saved_links[target])
            if (
                not attachment
                and decision == "review"
                and re.search(r"allegato|attachment|download", label, re.I)
                and not document_list
            ):
                self.report(f"Needs review: {label.strip()} ({target})")
            if decision == "selected" or package or document_list:
                if target not in self.seen and all(t != target for t, _ in self.queue):
                    self.labels[target] = label
                    self.queue.append((target, depth + 1))

    def _write_manifest(self, url):
        """Write down every file that the buyer lists, with what happened to it."""
        # Persist a manifest of every listed attachment and its final status.
        # services/coverage.py reads it later.
        if self.listed:
            self.folder.mkdir(parents=True, exist_ok=True)
            entries = list(self.listed.values())
            for entry in entries:
                if entry["status"] == "saved":
                    entry.pop("reason", None)
            saved = sum(e["status"] == "saved" for e in entries)
            for entry in entries:
                if entry["status"] == "review":
                    self.report(
                        f"Needs review: {entry['name']}: {entry.get('reason', 'download incomplete')}"
                    )
            manifest = self.folder / f"attachments-{self.inventory_key}.json"
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.folder, delete=False) as tmp:
                json.dump(
                    dict(page=url, listed=len(entries), saved=saved, attachments=entries, review=self.review),
                    tmp,
                    ensure_ascii=False,
                    indent=2,
                )
            Path(tmp.name).replace(manifest)
            self.report(f"Public download links: {saved}/{len(entries)} saved")
