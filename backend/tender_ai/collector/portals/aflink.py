"""Read the public tender pages of AFLink portals, such as PlaceVdA or ACI.

These portals share one address, DettaglioProcedura.asp?ID=123. Newer ones
draw the page in the browser, so its text comes from their public data feed.
Older ones answer with a normal page, which the general crawler reads.
"""

import json
from html import unescape
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

MAX_BYTES = 5_000_000


def tender_key(url):
    """Return the tender number from an AFLink address, or None."""
    parts = urlsplit(url)
    path = parts.path.lower().replace("//", "/")
    if path not in ("/application/customdoc/dettaglioprocedura.asp", "/application/portale/index.asp"):
        return None
    query = {name.lower(): values for name, values in parse_qs(parts.query).items()}
    number = (query.get("id") or [""])[0]
    return number if number.isdigit() else None


def _read(session, url, headers, fetch):
    """Return the "response" part of one answer, or None when the portal has no such feed."""
    body = bytearray()
    try:
        with fetch(session, url, headers) as response:
            if "json" not in response.headers.get("Content-Type", "").lower():
                return None
            for chunk in response.iter_content(65536):
                body.extend(chunk)
                if len(body) > MAX_BYTES:
                    raise ValueError("AFLink page too large")
        answer = json.loads(body)
    except (requests.HTTPError, json.JSONDecodeError):
        return None
    return answer.get("response") if isinstance(answer, dict) and answer.get("status") else None


def fetch_page(session, url, headers, fetch):
    """Return the HTML of a tender from the data feed, or None for older portals."""
    key = tender_key(url)
    parts = urlsplit(url)
    feed = f"{parts.scheme}://{parts.netloc}/rest/api/v1/Rss/"
    detail = _read(
        session,
        feed + "GetRssDetailById?" + urlencode({"idDoc": key, "key": "BandiPubblici"}),
        headers,
        fetch,
    )
    if not isinstance(detail, dict) or not detail.get("typeDoc"):
        return None
    query = {
        "idDoc": key,
        "typeDoc": detail["typeDoc"],
        "ml_xslt": detail.get("mlXslt") or "",
        "key": "BandiPubblici",
    }
    page = _read(session, feed + "GetRssDetail?" + urlencode(query), headers, fetch)
    if not isinstance(page, str):
        return None
    # The page is wrapped as text inside an XML message.
    return unescape(page) if "&lt;" in page else page
