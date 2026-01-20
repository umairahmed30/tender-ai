"""Find a TED notice on Sintel and submit its public attachment forms.

Sintel (Lombardy's e-procurement portal) does not expose direct file links.
Attachments are downloaded by posting a form back to the same JSF detail page.
This module locates the right tender, verifies its identity against the TED
notice, and extracts the form fields needed for each download.
"""

import json
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit

from tender_ai.collector.title_match import (
    codes,
    deadlines,
    iso_date,
    pick,
    points,
    same_buyer,
    search_words,
)

HOST = "www.sintel.regione.lombardia.it"
SEARCH = f"https://{HOST}/eprocdata/sintelSearch.xhtml"
DETAIL = f"https://{HOST}/eprocdata/auctionDetail.xhtml"


def is_directory(url):
    """True when the URL is a start or search page rather than one tender.

    ARIA runs Sintel, so notices with ARIA's own website are published there too.
    """
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host == "ariaspa.it" or host.endswith(".ariaspa.it"):
        return True
    # The address without "www" does not exist, but some buyers write it.
    return host in (HOST, HOST.removeprefix("www.")) and "auctiondetail" not in parts.path.lower()


def saved_detail(manifest):
    """Reuse the tender detail URL saved by an earlier run, if valid."""
    if not manifest.is_file():
        return None
    try:
        entry = json.loads(manifest.read_text())["attachments"][0]
        candidate = entry["url"]
        if re.fullmatch(re.escape(DETAIL) + r"\?id=\d+", candidate):
            return candidate
    except (ValueError, OSError, IndexError, KeyError, TypeError):
        return None
    return None


class Forms(HTMLParser):
    """Collect JSF form fields and attachment buttons from a Sintel page.

    `forms` maps form name -> [(field, value)]. `buttons` contains
    (label, fields, button name) tuples; the button name must be included in
    the POST body to trigger one specific download.
    """

    def __init__(self):
        super().__init__()
        self.forms = {}
        self.current = None
        self.buttons = []
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = attrs.get("name")
            self.forms[self.current] = []
        if not self.current:
            return
        if tag == "input" and attrs.get("name"):
            if attrs.get("type") in ("radio", "checkbox") and "checked" not in attrs:
                return
            self.forms[self.current].append((attrs["name"], attrs.get("value", "")))
        if tag == "a":
            match = re.search(r"\{'([\w:]+)':'\1'\}", attrs.get("onclick", ""))
            if match and match[1].startswith(self.current + ":"):
                self.anchor = [self.current, match[1], ""]

    def handle_data(self, text):
        if self.anchor:
            self.anchor[2] += text

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None
        if tag == "a" and self.anchor:
            form, key, label = self.anchor
            name = " ".join(label.split())
            if name and not name.lower().startswith("scarica tutti"):
                self.buttons.append((name, self.forms[form], key))
            self.anchor = None


def read_html(response):
    """Read a Sintel response with a size cap; reject unexpected redirects."""
    response.raise_for_status()
    if response.is_redirect:
        raise ValueError("Sintel redirected the public form")
    data = bytearray()
    for chunk in response.iter_content(65536):
        data.extend(chunk)
        if len(data) > 3_000_000:
            raise ValueError("Sintel page too large")
    return data.decode("utf-8", "replace")


def confirms_detail(html, notice):
    """Check that a Sintel detail page is the tender from the TED notice."""
    if any(code in html for code in codes(notice)):
        return True
    cells = [unescape(cell).strip() for cell in re.findall(r'<div class="col-lg-3">([^<]+)', html)]
    buyer = next((cell for cell in cells if same_buyer(notice, cell)), "")
    date = next((cell for cell in cells if iso_date(cell) in deadlines(notice)), "")
    return any(points(notice, cell, buyer, date) is not None for cell in cells)


def entries(html):
    """Return (detail URL, title, buyer, deadline) for each row of a search result."""
    found = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S | re.I):
        link = re.search(r'href="auctionDetail\.xhtml\?id=(\d+)">([^<]+)</a>', row)
        if not link:
            continue
        cells = [
            " ".join(unescape(re.sub("<[^>]+>", " ", cell)).split())
            for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S | re.I)
        ]
        if len(cells) >= 4:
            found.append((f"{DETAIL}?id={link[1]}", link[2], cells[1], cells[-1]))
    return found


def search(session, notice, headers, fetch):
    """Search the open tenders on Sintel by their code, then by telling title words.

    A result page shows only ten tenders, so closed ones are left out.
    """
    # Load the search page once to capture the current JSF form state.
    with fetch(session, SEARCH, headers) as response:
        page = read_html(response)
    for code in codes(notice):
        page = _submit(session, page, ":cigCodeArca", code, headers)
        if len(found := {link for link, *_ in entries(page)}) == 1:
            return found.pop()
    found = []
    for word in search_words(notice):
        page = _submit(session, page, ":auctionName", word.upper(), headers)
        found += entries(page)
        if match := pick(notice, found):
            return match
    return None


def _submit(session, page, field, value, headers):
    """Send the search form with one field filled in. The other values are JSF tokens."""
    parser = Forms()
    parser.feed(page)
    fields = next(
        (items for items in parser.forms.values() if any(key.endswith(":auctionName") for key, _ in items)),
        None,
    )
    if not fields:
        raise ValueError("Sintel search form unavailable")
    prefix = next(key for key, _ in fields if key.endswith(":auctionName")).removesuffix(":auctionName")
    status = prefix + ":auctionStatus"
    # Both search fields are set, so a value from the search before cannot stay.
    ours = {prefix + ":auctionName": "", prefix + ":cigCodeArca": "", prefix + field: value}
    data = [(key, ours.get(key, old)) for key, old in fields if key != status]
    with session.post(
        SEARCH,
        data=[*data, (status, "Open")],
        headers=headers,
        timeout=45,
        stream=True,
        allow_redirects=False,
    ) as response:
        return read_html(response)
