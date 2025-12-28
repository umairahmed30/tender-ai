"""Match service aliases against notice titles and order by deadline."""

import re
from html import unescape


def validate_profile(profile):
    # Validate the profile shape early for clear error messages.
    services = profile.get("services")
    if not isinstance(profile.get("name"), str) or not isinstance(services, dict) or not services:
        raise ValueError("A profile needs a name and a services object.")
    for aliases in services.values():
        if (
            not isinstance(aliases, list)
            or not aliases
            or not all(isinstance(a, str) and a.strip() for a in aliases)
        ):
            raise ValueError("Give each service at least one search phrase.")


def match_notice(title, notice, services, today):
    """Return the deadline group, label and matching services, or None."""
    titles = notice.get("notice-title", {})
    text = " ".join(unescape(" ".join([title or "", titles.get("eng", "")])).casefold().split())

    # A service matches when any of its aliases appears as a whole phrase.
    evidence = []
    for service, aliases in services.items():
        for phrase in aliases:
            if re.search(r"(?<!\w)" + re.escape(phrase.strip().casefold()) + r"(?!\w)", text):
                evidence.append(f"{service} — “{phrase}”")
                break
    if not evidence:
        return None

    # Sort key: upcoming/current deadlines (0), unknown (1), passed (2).
    dates = notice.get("deadline-receipt-tender-date-lot") or []
    if isinstance(dates, str):
        dates = [dates]
    days = sorted({d[:10] for d in dates if isinstance(d, str) and re.match(r"^\d{4}-\d{2}-\d{2}", d)})
    status = "Deadline unknown"
    bucket = 1
    if days:
        bucket = 0 if days[-1] >= today else 2
        status = "Recorded deadline" if len(days) == 1 else "Recorded lot deadlines"
        status += ": " + ", ".join(days)
        if bucket == 2:
            status += " (passed)"
    return bucket, status, evidence
