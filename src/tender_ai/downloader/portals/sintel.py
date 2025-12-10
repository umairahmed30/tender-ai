"""Find a TED notice on Sintel and submit its public attachment forms.

Sintel (Lombardy's e-procurement portal) does not expose direct file links.
Attachments are downloaded by posting a form back to the same JSF detail page.
This module locates the right tender, verifies its identity against the TED
notice, and extracts the form fields needed for each download.
"""

import json
import re
import unicodedata
from html.parser import HTMLParser
from urllib.parse import urlsplit

from tender_ai.downloader.tender_directory import words

HOST = "www.sintel.regione.lombardia.it"
SEARCH = f"https://{HOST}/eprocdata/sintelSearch.xhtml"
DETAIL = f"https://{HOST}/eprocdata/auctionDetail.xhtml"


def is_directory(url):
    """True when the URL is Sintel's search/home page rather than a tender."""
    parts = urlsplit(url)
    return parts.hostname == HOST and parts.path in ("", "/", "/eprocdata/sintelSearch.xhtml")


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


def normalized_title(text):
    """Strip accents and reduce a title to normalized words."""
    decomposed = unicodedata.normalize("NFKD", text)
    return words("".join(c for c in decomposed if not unicodedata.combining(c)))


def identity(notice):
    """Return the (title words, buyer words, deadline set) used for matching."""
    title = normalized_title((notice or {}).get("notice-title", {}).get("ita", "").split(" – ")[-1])
    buyers = (notice or {}).get("buyer-name", {}).get("ita", [])
    if isinstance(buyers, str):
        buyers = [buyers]
    deadlines = (notice or {}).get("deadline-receipt-tender-date-lot") or []
    if isinstance(deadlines, str):
        deadlines = [deadlines]
    dates = {"/".join(d[:10].split("-")[::-1]) for d in deadlines}
    return title, [words(b) for b in buyers if b], dates


def confirms_detail(html, notice):
    """Check that a Sintel detail page is the tender from the TED notice."""
    title, buyers, dates = identity(notice)
    cells = re.findall(r'<div class="col-lg-3">([^<]+)', html)
    return (
        title in [normalized_title(c) for c in cells]
        and any(words(c) in buyers for c in cells)
        and any(c.strip()[:10] in dates for c in cells)
    )


def matches(html, notice):
    """Return detail URLs from a search-results page that match the notice."""
    title, buyers, dates = identity(notice)
    found = set()
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S | re.I):
        link = re.search(r'href="auctionDetail\.xhtml\?id=(\d+)">([^<]+)</a>', row)
        if not link:
            continue
        cells = [
            " ".join(re.sub("<[^>]+>", " ", cell).split())
            for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S | re.I)
        ]
        if len(cells) < 4 or words(cells[1]) not in buyers:
            continue
        if cells[-1][:10] in dates and normalized_title(link[2]) == title:
            found.add(DETAIL + "?id=" + link[1])
    return found


def search(session, notice, headers, fetch):
    """Search Sintel by distinctive title words and return one unique match."""
    title = (notice or {}).get("notice-title", {}).get("ita", "").split(" – ")[-1]
    terms = sorted(dict.fromkeys(words(title)), key=len, reverse=True)
    if len(terms) < 3:
        return None

    # Load the search page once to capture the current JSF form state.
    with fetch(session, SEARCH, headers) as response:
        page = read_html(response)
    for term in terms[:2]:
        parser = Forms()
        parser.feed(page)
        fields = next(
            (
                items
                for items in parser.forms.values()
                if any(key.endswith(":auctionName") for key, value in items)
            ),
            None,
        )
        if not fields:
            raise ValueError("Sintel search form unavailable")

        # Only the auction-name field is changed; the rest are JSF tokens.
        data = [(k, term.upper() if k.endswith(":auctionName") else v) for k, v in fields]
        with session.post(
            SEARCH, data=data, headers=headers, timeout=25, stream=True, allow_redirects=False
        ) as response:
            page = read_html(response)
        candidates = matches(page, notice)
        if candidates:
            # Ambiguous titles are left for manual review.
            return candidates.pop() if len(candidates) == 1 else None
    return None
