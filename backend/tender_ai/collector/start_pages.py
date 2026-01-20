"""Find the specific tender page behind a generic buyer-directory link.

Many TED notices point at a portal homepage or search page instead of the
tender itself. This module matches the saved notice (title, buyer, deadline,
CIG) against each supported directory and returns the unique detail URL.
"""

import json
import re
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin, urlsplit

from tender_ai.collector.title_match import buyers, codes, deadlines, iso_date, pick, search_words


def notice_context(raw_path, tender_id):
    """Load the raw TED notice for a tender from its saved API run."""
    if not raw_path or not Path(raw_path).is_file():
        return {}
    return next(
        (
            n
            for n in json.loads(Path(raw_path).read_text()).get("notices", [])
            if n.get("publication-number") == tender_id
        ),
        {},
    )


def words(text):
    """Normalize text to a list of lowercase alphanumeric words."""
    return re.findall(r"[^\W_]+", unescape(text or "").casefold())


PORTALEGARE = ("/portale", "/portalegare/index.php", "/portalegare/index.php/bandi")


def is_directory(parts):
    """True when an address is a portal's start page or list instead of one tender."""
    path = parts.path.rstrip("/").lower()
    if path == "/announcements" or path.startswith("/list/tender/"):
        return True
    return not parts.query and path in ("", "/index.html", "/index.php", "/home", *PORTALEGARE)


def resolve(session, homepage, notice, headers, fetch, markup=""):
    """Return the unique tender detail URL for a directory homepage.

    Supports the acquistitelematici JSON directory, which many buyers run under
    their own address, and a few HTML listing portals. Returns None when no
    single confident match can be found.
    """
    host = urlsplit(homepage).hostname
    if not host or not notice:
        return None
    if host.endswith((".acquistitelematici.it", ".albofornitori.net")) or "/list/tender/" in markup:
        return resolve_feed(session, homepage, notice, headers, fetch)
    return resolve_listing(session, homepage, notice, headers, fetch)


def resolve_feed(session, homepage, notice, headers, fetch):
    """Search the public JSON directory of an acquistitelematici site."""

    def search(field, value):
        params = {f"query[$or][0][{field}][$like]": value, "$limit": 100}
        with fetch(session, urljoin(homepage, "/ws/tender/fe?" + urlencode(params)), headers) as response:
            body = bytearray()
            for chunk in response.iter_content(65536):
                body.extend(chunk)
                if len(body) > 4_000_000:
                    raise ValueError("Directory result too large")
        rows = json.loads(body).get("data", [])
        return [row for row in rows if re.fullmatch(r"/tender/\d+/?", row.get("url_tender") or "")]

    for code in codes(notice):
        for row in search("cig_number", code):
            if code in str(row.get("cig_number")).upper():
                return urljoin(homepage, row["url_tender"])
    entries = []
    # The notice names this site as the buyer's own, so every entry there is the buyer's.
    owner = " ".join(buyers(notice)[:1])
    for word in search_words(notice):
        for row in search("title", word):
            entries.append((row["url_tender"], row.get("title"), owner, str(row.get("expiring_date") or "")))
        if match := pick(notice, entries):
            return urljoin(homepage, match)
    return None


LISTING_PAGES = 8


def resolve_listing(session, homepage, notice, headers, fetch):
    """Find a tender in the public HTML list of a portalegare, traspare or TuttoGare site."""
    host = urlsplit(homepage).hostname or ""
    pages = 1
    if host == "portalegare.cittametropolitanaroma.it" or "/portalegare/" in homepage:
        directory, element = "/portalegare/index.php/bandi", "tr"
        target = r"""href=["'](/portalegare/index.php/bandi\?getdettaglio=yes[^"']+)["']"""
    elif host == "cuc.regione.molise.it" or host.endswith(".traspare.com"):
        directory, element, pages = "/announcements?status=2", "article", LISTING_PAGES
        target = r"""href=["'](/announcements/\d+)["']"""
    elif host.endswith(".tuttogare.it"):
        directory, element = "/", "a"
        target = r"""href=["'](/gare/dettaglio\.php\?codice=\d+)["']"""
    else:
        return None

    entries = []
    for page in range(1, pages + 1):
        address = directory if page == 1 else f"/announcements?page={page}&status=2"
        listing = read_directory(session, urljoin(homepage, address), headers, fetch)
        rows = re.findall(rf"<{element}\b[^>]*>.*?</{element}>", listing, re.I | re.S)
        for row in rows:
            if link := re.search(target, row):
                text = " ".join(unescape(re.sub("<[^>]+>", " ", row)).split())
                if any(code in text for code in codes(notice)):
                    return urljoin(homepage, unescape(link[1]))
                heading = re.search(r"<h2\b[^>]*>(.*?)</h2>", row, re.S)
                title = unescape(re.sub("<[^>]+>", " ", heading[1])) if heading else text
                buyer = " ".join(buyers(notice)[:1]) if element == "a" else text
                entries.append((unescape(link[1]), title, buyer, _row_date(text, notice)))
        if match := pick(notice, entries):
            return urljoin(homepage, match)
        if not rows or f"page={page + 1}" not in listing:
            break
    return None


def _row_date(text, notice):
    """Return the date of a row that is a deadline of the notice, or else its first date."""
    dates = [iso_date(text) for text in re.findall(r"\d{2}/\d{2}/\d{4}", text)]
    return next((date for date in dates if date in deadlines(notice)), dates[0] if dates else "")


EMPULIA = "http://www.empulia.it/tno-a/empulia/Empulia/SitePages/"
CONSIP = "https://www.consip.it"


def read_directory(session, url, headers, fetch):
    """Read a directory HTML page with a size cap."""
    with fetch(session, url, headers) as response:
        body = bytearray()
        for chunk in response.iter_content(65536):
            if len(body) + len(chunk) > 2_000_000:
                raise ValueError("Tender directory page exceeds 2 MB")
            body.extend(chunk)
        return body.decode("utf-8", errors="replace")


def empulia_rows(session, condition, headers, fetch):
    """Return (cells, detail link) for each tender that fits a filter of the public list."""
    url = EMPULIA + "Bandi%20di%20gara%20new.aspx?expired=0&type=All&filtro=" + quote("1=1 and " + condition)
    page = read_directory(session, url, headers, fetch)
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.S | re.I):
        cells = [
            unescape(re.sub("<[^>]+>", "", cell)).strip()
            for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S | re.I)
        ]
        link = re.search(r'href="([^"]+New_Dettaglio[^"]+)"', row, re.I)
        # EmPULIA columns: [.., subject, buyer, amount, deadline, CIG, ..].
        if len(cells) >= 5 and link and link[1].startswith(EMPULIA):
            yield cells, unescape(link[1])


def resolve_empulia(session, notice, headers, fetch):
    """Match a TED notice to its EmPULIA detail page.

    The code of the tender decides. Without one, the list is filtered by the exact deadline
    and rows are compared on buyer, subject and title: one unique result only.
    """
    for code in codes(notice):
        # The list expects the percent signs of its own search form, which are encoded twice.
        for cells, link in empulia_rows(session, f"CIG like '%25{code}%25'", headers, fetch):
            if code in " ".join(cells[5:]):
                return link
    title = words(notice.get("notice-title", {}).get("ita", "").split(" – ")[-1])
    buyers = notice.get("buyer-name", {}).get("ita", [])
    if isinstance(buyers, str):
        buyers = [buyers]
    deadlines = notice.get("deadline-receipt-tender-date-lot") or []
    if isinstance(deadlines, str):
        deadlines = [deadlines]
    dates = {d[:10] for d in deadlines if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d[:10])}
    if len(title) < 3 or len(dates) != 1:
        return None
    date = dates.pop()
    # This is the public directory's date-range filter. Only ISO dates enter it.
    day = f"DtScadenzaBandoTecnical >='{date}' and DtScadenzaBandoTecnical <'{date}T23:59:00'"
    matches = set()
    for cells, link in empulia_rows(session, day, headers, fetch):
        if cells[4][:10] != "/".join(date.split("-")[::-1]):
            continue
        if words(cells[2]) not in [words(b) for b in buyers] or "revocato" in words(cells[1]):
            continue

        # TED sometimes omits prepositions and truncates long titles, so
        # compare words instead of requiring an exact string.
        subject = words(cells[1])
        if not all(term in subject for term in title[:-1] if len(term) >= 4):
            continue
        if not any(
            word == title[-1] or (len(title[-1]) >= 6 and word.startswith(title[-1])) for word in subject
        ):
            continue
        if len(set(title) & set(subject)) < 3:
            continue
        matches.add(link)
    return matches.pop() if len(matches) == 1 else None


def resolve_consip(session, notice, headers, fetch):
    """Match a TED notice to a Consip tender page using the SIGEF ID + deadline."""
    buyers = notice.get("buyer-name", {}).get("ita", [])
    if isinstance(buyers, str):
        buyers = [buyers]
    if not any("".join(words(b)) in ("consip", "consipspa") for b in buyers):
        return None
    title = notice.get("notice-title", {}).get("ita", "")
    ids = re.findall(r"\bID\s*(\d+)\b", title, re.I)
    if len(ids) != 1:
        return None
    query = CONSIP + "/imprese/bandi?field_bandi_idsigef=" + ids[0]
    listing = read_directory(session, query, headers, fetch)
    links = set(re.findall(r'href="(/bandi/[\w-]+-id-' + ids[0] + r')"', listing))
    if len(links) != 1:
        return None
    candidate = CONSIP + links.pop()
    page = read_directory(session, candidate, headers, fetch)
    # Confirm the detail page's offer deadline matches the TED deadline.
    deadline = re.search(
        r"Ricezione offerte</div>\s*<div[^>]*>\s*<span[^>]*><time[^>]*>(\d{2}/\d{2}/\d{4})", page
    )
    dates = notice.get("deadline-receipt-tender-date-lot") or []
    if isinstance(dates, str):
        dates = [dates]
    if deadline and deadline[1] in {"/".join(d[:10].split("-")[::-1]) for d in dates}:
        return candidate
    return None


def directory_section(host, markup, notice):
    """Select one notice's section on pages listing many separate tenders."""
    title = (notice or {}).get("notice-title", {}).get("ita", "").split(" – ")[-1]
    terms = words(title)
    if len(terms) < 5:
        return None
    matches = []
    if host == "www.polimi.it":
        dates = notice.get("deadline-receipt-tender-date-lot") or []
        if isinstance(dates, str):
            dates = [dates]
        deadlines = {f"{date[8:10]}-{date[5:7]}-{date[2:4]}" for date in dates}
        for card in markup.split('<div class="card card--editorial">')[1:]:
            heading = re.search(r'<span class="title">(.*?)</span>', card, re.S)
            if not heading or words(heading[1])[: len(terms)] != terms:
                continue
            if any(date in card for date in deadlines):
                target = re.search(r'href="(/imprese/bandi-per-le-imprese/bandi-di-gara/[^"?]+)"', card)
                if target:
                    matches.append(target[1])
    elif host == "www.ags.vr.it":
        # AGS displays the publication period instead of the submission deadline.
        # Require the full sequence of significant title words, including project IDs.
        expected = [word for word in terms if word != "in"]
        for section in markup.split('<li class="bando entry">')[1:]:
            heading = re.search(r"<h6>(.*?)</h6>", section, re.S)
            if heading:
                actual = [word for word in words(heading[1]) if word != "in"]
                if actual[: len(expected)] == expected:
                    matches.append(section.split("</ul>", 1)[0])
    return matches[0] if len(matches) == 1 else None
