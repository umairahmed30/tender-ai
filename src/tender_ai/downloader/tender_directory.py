"""Find the specific tender page behind a generic buyer-directory link.

Many TED notices point at a portal homepage or search page instead of the
tender itself. This module matches the saved notice (title, buyer, deadline,
CIG) against each supported directory and returns the unique detail URL.
"""

import json
import re
from difflib import SequenceMatcher
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin, urlsplit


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


def resolve(session, homepage, notice, headers, fetch):
    """Return the unique tender detail URL for a directory homepage.

    Supports the acquistitelematici JSON directory and a few HTML listing
    portals. Returns None when no single confident match can be found.
    """
    host = urlsplit(homepage).hostname
    if not host or not notice:
        return None
    if not host.endswith(".acquistitelematici.it"):
        return resolve_listing(session, homepage, notice, headers, fetch)

    # Directory entries use the part of the title after the last "–".
    title = notice.get("notice-title", {}).get("ita", "")
    terms = words(title.split(" – ")[-1])
    if len(terms) < 6:
        return None
    deadline = {d[:10] for d in notice.get("deadline-receipt-tender-date-lot", [])}

    # The public directory accepts its own title filter. Use distinctive terms,
    # then verify identity independently against the returned record.
    keys = sorted(set(terms), key=lambda s: (-len(s), s))[:3]
    matches = set()
    for key in keys:
        params = {"query[$or][0][title][$like]": key, "$limit": 100}
        url = f"https://{host}/ws/tender/fe?" + urlencode(params)
        with fetch(session, url, headers) as response:
            body = bytearray()
            for chunk in response.iter_content(65536):
                body.extend(chunk)
                if len(body) > 4_000_000:
                    raise ValueError("Directory result too large")
            records = json.loads(body).get("data", [])
        for row in records:
            entry = words(row.get("title"))
            path = row.get("url_tender") or ""
            if not re.fullmatch(r"/tender/\d+/?", path) or not entry:
                continue
            # A 10-character CIG embedded in the title is a strong identity.
            cig = str(row.get("cig_number") or "").lower()
            exact_id = len(cig) == 10 and cig in terms
            # Otherwise require the same deadline plus a similar title.
            same_date = str(row.get("expiring_date") or "")[:10] in deadline
            similar = SequenceMatcher(None, terms, entry, autojunk=False).ratio() >= 0.72
            if exact_id or (same_date and similar):
                matches.add(f"https://{host}{path}")
    return matches.pop() if len(matches) == 1 else None


def resolve_listing(session, homepage, notice, headers, fetch):
    """Match a dated public listing and confirm the TED title before collecting.

    Used for portalegare / traspare-style HTML directories: find a row with the
    tender's deadline and title, then confirm the detail page contains the
    full title before returning its URL.
    """
    host = urlsplit(homepage).hostname or ""
    if host == "portalegare.cittametropolitanaroma.it":
        directory = "/portalegare/index.php/bandi"
        element = "tr"
    elif host == "cuc.regione.molise.it" or host.endswith(".traspare.com"):
        directory = "/announcements?status=2"
        element = "article"
    else:
        return None
    title = words(notice.get("notice-title", {}).get("ita", "").split(" – ")[-1])
    deadlines = notice.get("deadline-receipt-tender-date-lot") or []
    if isinstance(deadlines, str):
        deadlines = [deadlines]
    dates = {"/".join(d[:10].split("-")[::-1]) for d in deadlines if isinstance(d, str)}
    if len(title) < 4 or not dates:
        return None

    listing = read_directory(session, urljoin(homepage, directory), headers, fetch)
    matches = set()
    for row in re.findall(rf"<{element}\b[^>]*>(.*?)</{element}>", listing, re.I | re.S):
        # First cheap filter: the row must mention the tender deadline.
        if not any(date in row for date in dates):
            continue
        text = " ".join(words(re.sub("<[^>]+>", " ", row)))
        if element == "article":
            if " ".join(title) not in text:
                continue
            link = re.search(r"""href=["'](/announcements/\d+)["']""", row)
        else:
            if " ".join(title[:3]) not in text:
                continue
            link = re.search(r"""href=["'](/portalegare/index.php/bandi\?getdettaglio=yes[^"']+)["']""", row)
        if link:
            matches.add(urljoin(homepage, unescape(link[1])))

    # Only a single match is safe; multiple rows mean manual review.
    if len(matches) != 1:
        return None
    candidate = matches.pop()

    # Confirm the detail page itself contains the full title.
    if element == "tr":
        detail = read_directory(session, candidate, headers, fetch)
        if " ".join(title) not in " ".join(words(re.sub("<[^>]+>", " ", detail))):
            return None
    return candidate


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


def resolve_empulia(session, notice, headers, fetch):
    """Match a TED notice to its EmPULIA detail page.

    EmPULIA is filtered by the exact deadline, then rows are compared on buyer,
    subject and title. The matching is conservative: one unique result only.
    """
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
    date_filter = f"1=1 and DtScadenzaBandoTecnical >='{date}' and DtScadenzaBandoTecnical <'{date}T23:59:00'"
    url = EMPULIA + "Bandi%20di%20gara%20new.aspx?expired=0&type=All&filtro=" + quote(date_filter)
    page = read_directory(session, url, headers, fetch)
    matches = set()
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.S | re.I):
        cells = [
            unescape(re.sub("<[^>]+>", "", cell)).strip()
            for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S | re.I)
        ]
        # EmPULIA columns: [.., subject, buyer, .., deadline, ..].
        if len(cells) < 5 or cells[4][:10] != "/".join(date.split("-")[::-1]):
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
        link = re.search(r'href="([^"]+New_Dettaglio[^"]+)"', row, re.I)
        if link and link[1].startswith(EMPULIA):
            matches.add(unescape(link[1]))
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
