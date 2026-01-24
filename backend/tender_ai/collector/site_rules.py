"""Follow each website's robots.txt: which pages tools may open, and how fast."""

import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests

# A long-running update reads the rules of a site again after this time.
KEEP = 6 * 3600
# A site may ask for slow visits. Longer pauses than this would block the whole update.
MAX_PAUSE = 10

_RULES = {}


def load(session, url, headers, fetch):
    """Return the rules of a site, or None when the site cannot tell them right now.

    A site without robots.txt allows access. A site whose rules fail to load
    must not be visited, as the robots.txt standard (RFC 9309) demands.
    """
    rules = RobotFileParser()
    try:
        with fetch(session, urljoin(url, "/robots.txt"), headers) as response:
            body = next(response.iter_content(500_000), b"")
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code >= 500:
            return None
        body = b""
    text = body.decode("utf-8", errors="replace")
    # Some sites answer every unknown address with their home page.
    rules.parse([] if "<html" in text[:2000].lower() else text.splitlines())
    return rules


def rules_for(session, url, headers, fetch):
    """Return a site's robots.txt rules. They are kept for a while, so each visit does not ask again."""
    parts = urlsplit(url)
    site = f"{parts.scheme}://{parts.netloc}"
    known = _RULES.get(site)
    if not known or time.monotonic() - known[1] > KEEP:
        known = _RULES[site] = (load(session, url, headers, fetch), time.monotonic())
    return known[0]


def refusal(session, url, headers, fetch):
    """Say why a page must not be opened. Returns an empty text when it is allowed."""
    rules = rules_for(session, url, headers, fetch)
    host = urlsplit(url).hostname
    if rules is None:
        return f"{host} cannot show its rules for automated tools right now"
    if not rules.can_fetch(headers.get("User-Agent", "*"), url):
        return f"{host} asks automated tools not to use this page"
    return ""


def pause(session, url, headers, fetch):
    """Return the seconds that a site wants between two visits, or 0."""
    rules = rules_for(session, url, headers, fetch)
    delay = rules.crawl_delay(headers.get("User-Agent", "*")) if rules else None
    return min(float(delay), MAX_PAUSE) if delay else 0
