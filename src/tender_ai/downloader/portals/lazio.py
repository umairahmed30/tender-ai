"""Read the public attachment list for tenders on Lazio's Centrale Acquisti.

The tender page is empty until its JavaScript calls a public JSON feed. This
module calls the same feed and turns each published attachment into a direct
download link on the STELLA file server, with the buyer's SHA-256 checksum.
"""

import json
import re
from urllib.parse import parse_qs, quote, urlsplit

HOST = "centraleacquisti.regione.lazio.it"
FEED = f"https://{HOST}/o/centrale-acquisti-service-rest/feed/getXmlDocument"
FILES = (
    "https://stella.regione.lazio.it/application/CTL_Library/functions/field/DisplayAttach.ASP"
    "?OPERATION=DISPLAY&FIELD=Allegato&PATH=%2E%2E%2F&TECHVALUE="
)


def tender_key(url):
    """Return (document ID, document type) for a tender page, otherwise None."""
    parts = urlsplit(url)
    if parts.hostname != HOST or not parts.path.rstrip("/").endswith("/dettaglio-bando"):
        return None
    query = parse_qs(parts.query)
    number, kind = query.get("id_doc", [""])[0], query.get("tipo_doc", [""])[0]
    if re.fullmatch(r"[0-9]+", number) and re.fullmatch(r"[A-Z_]+", kind):
        return number, kind
    return None


def attachments(body):
    """Return (filename, download URL, checksum) for each file in the feed.

    A stored file is described as name*extension*size*key*SHA256*checksum*date.
    The same file can appear in several sections, so repeats are dropped.
    """
    found = {}

    def visit(item):
        if isinstance(item, dict):
            for value in item.values():
                visit(value)
        elif isinstance(item, list):
            for value in item:
                visit(value)
        elif isinstance(item, str):
            match = re.fullmatch(r"([^*]+)\*\w+\*\d+\*\w+\*SHA256\*([0-9a-f]{64})\*.*", item, re.I)
            if match and match[2].lower() not in found:
                url = FILES + quote(item, safe="*") + "&FORMAT=I%2CN"
                found[match[2].lower()] = (match[1].strip(), url)

    visit(json.loads(body))
    return [(name, url, checksum) for checksum, (name, url) in found.items()]


def fetch_attachments(session, key, headers):
    """Request the feed for one tender and list its attachments."""
    number, kind = key
    with session.post(
        FEED,
        json={"idDoc": number, "typeDoc": kind, "ml_xslt": "", "params": ""},
        headers={**headers, "Accept": "application/json"},
        timeout=(6, 30),
        stream=True,
        allow_redirects=False,
    ) as response:
        response.raise_for_status()
        if response.is_redirect:
            raise ValueError("Lazio attachment feed redirected")
        body = bytearray()
        for chunk in response.iter_content(65536):
            body.extend(chunk)
            if len(body) > 4_000_000:
                raise ValueError("Lazio attachment feed too large")
    return attachments(body)
