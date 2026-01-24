"""Match service aliases and other profile fields against notice metadata."""

import re
from html import unescape

from tender_ai.matching.records import check_certificates, check_contracts


def validate_profile(profile):
    """Validate the profile shape early for clear error messages."""
    if not isinstance(profile, dict):
        raise ValueError("A profile must be a JSON object.")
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
    turnover = profile.get("annual_turnover_eur_ex_vat")
    if turnover is not None:
        amounts = turnover.values() if isinstance(turnover, dict) else [None]
        if not all(type(a) in (int, float) and 0 <= a < float("inf") for a in amounts):
            raise ValueError("annual_turnover_eur_ex_vat must map each year to an amount in euros.")
    for key in ("cpv_prefixes", "regions", "certifications"):
        if key in profile:
            values = profile[key]
            if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
                raise ValueError(f"{key} must be a list of non-empty strings.")
    check_certificates(profile)
    check_contracts(profile)


def valid_certificates(profile, today):
    """Split the declared certificates into those that are valid today and those that ran out."""
    dates = profile.get("certificate_expiry") or {}
    held = profile.get("certifications") or []
    expired = [name for name in held if dates.get(name, "9999") < today]
    return [name for name in held if name not in expired], expired


def normalize_phrase(text):
    """Lowercase and collapse whitespace after decoding HTML entities."""
    return " ".join(unescape(text or "").casefold().split())


def notice_text(title, notice):
    """Collect the notice title in the stored language plus Italian and English."""
    titles = notice.get("notice-title", {}) if isinstance(notice, dict) else {}
    parts = [title or ""]
    if isinstance(titles, dict):
        for language in ("ita", "eng"):
            value = titles.get(language)
            if isinstance(value, str):
                parts.append(value)
            elif isinstance(value, list):
                parts.extend(str(item) for item in value if isinstance(item, str))
    return normalize_phrase(" ".join(parts))


def service_evidence(title, notice, services):
    """Return one readable alias match per service, or an empty list."""
    text = notice_text(title, notice)
    evidence = []
    for service, aliases in services.items():
        for phrase in aliases:
            if re.search(r"(?<!\w)" + re.escape(phrase.strip().casefold()) + r"(?!\w)", text):
                evidence.append(f"{service} — “{phrase}”")
                break
    return evidence


def notice_deadlines(notice):
    """Return sorted unique ISO dates from the saved TED notice."""
    if not isinstance(notice, dict):
        return []
    dates = notice.get("deadline-receipt-tender-date-lot") or []
    if isinstance(dates, str):
        dates = [dates]
    return sorted(
        {str(d)[:10] for d in dates if isinstance(d, str) and re.match(r"^\d{4}-\d{2}-\d{2}", str(d))}
    )
