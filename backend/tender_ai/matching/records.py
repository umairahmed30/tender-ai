"""The certificates and past contracts of a company, read from its saved profile.

Older profiles have only a certificate's name and end date, and a contract's title, year
and amount. The other fields are optional, so those profiles stay valid.
"""

import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

CATALOGUE = Path(__file__).parents[1] / "api" / "catalogue.json"
ROLES = ("sole", "lead", "member", "subcontractor")
CERTIFICATE_TEXTS = ("issuer", "number", "scope", "file")
CONTRACT_TEXTS = ("buyer", "file")
MAX_TEXT = 300


def is_day(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _short_texts(item, names):
    return all(isinstance(item.get(name, ""), str) and len(item.get(name, "")) <= MAX_TEXT for name in names)


def check_certificates(profile):
    """Raise ValueError when the details of a certificate cannot be used."""
    expiry = profile.get("certificate_expiry", {})
    if not isinstance(expiry, dict) or not all(is_day(day) for day in expiry.values()):
        raise ValueError("certificate_expiry must map each certificate to a date such as 2027-06-30.")
    details = profile.get("certificate_details", {})
    if not isinstance(details, dict) or not all(isinstance(item, dict) for item in details.values()):
        raise ValueError("certificate_details must map each certificate to its details.")
    for name, item in details.items():
        if not _short_texts(item, CERTIFICATE_TEXTS):
            raise ValueError(f"The details of a certificate can have up to {MAX_TEXT} characters each.")
        issued = item.get("issued")
        if issued and not is_day(issued):
            raise ValueError("Give the day a certificate was issued as year-month-day.")
        if issued and expiry.get(name, "9999") < issued:
            raise ValueError("A certificate cannot end before it was issued.")


def check_contracts(profile):
    """Raise ValueError when a past contract cannot be used."""
    contracts = profile.get("past_contracts", [])
    if not isinstance(contracts, list) or not all(_is_contract(item) for item in contracts):
        raise ValueError("Each past contract needs a title, the year it ended and an amount in euros.")
    for item in contracts:
        if not _short_texts(item, CONTRACT_TEXTS):
            raise ValueError(f"The details of a contract can have up to {MAX_TEXT} characters each.")
        start, end = item.get("start"), item.get("end")
        if any(day and not is_day(day) for day in (start, end)):
            raise ValueError("Give the first and last day of a contract as year-month-day.")
        if start and (end or f"{item['ended']}-12-31") < start:
            raise ValueError("A contract cannot end before it started.")
        if end and int(end[:4]) != item["ended"]:
            raise ValueError("The last day of a contract must be in the year it ended.")
        if item.get("role") and item["role"] not in ROLES:
            raise ValueError("The role in a contract must be sole, lead, member or subcontractor.")
        for key in ("services", "cpv"):
            values = item.get(key, [])
            if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
                raise ValueError("The kinds of work and CPV codes of a contract must be lists of words.")


def _is_contract(item):
    """Check the three things that every past contract must have."""
    if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
        return False
    year, amount = item.get("ended"), item.get("amount_eur")
    good_year = type(year) is int and 1950 <= year <= 2100
    return good_year and type(amount) in (int, float) and 0 <= amount < float("inf")


def certificates(profile):
    """List the certificates with everything known about them."""
    dates = profile.get("certificate_expiry") or {}
    details = profile.get("certificate_details") or {}
    return [
        {**details.get(name, {}), "name": name, "expires": dates.get(name, "")}
        for name in profile.get("certifications") or []
    ]


def contract_days(item):
    """Return (first day or None, earliest possible last day, latest possible last day)."""
    end = item.get("end")
    return item.get("start") or None, end or f"{item['ended']}-01-01", end or f"{item['ended']}-12-31"


@lru_cache(maxsize=1)
def kinds():
    """List the kinds of work of the company form, with their CPV codes and Italian words."""
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))["services"]


def kinds_of_codes(codes):
    """Name the kinds of work in our catalogue that CPV codes belong to."""
    digits = [re.sub(r"\D", "", str(code)) for code in codes]
    return {
        kind["name"]
        for kind in kinds()
        if any(code.startswith(prefix) for code in digits for prefix in kind["cpv"])
    }


def kinds_of_text(text):
    """Name the kinds of work whose Italian words stand in a text."""
    text = " ".join(str(text).casefold().split())
    return {
        kind["name"]
        for kind in kinds()
        if kind["name"].casefold() in text
        or any(re.search(rf"(?<!\w){re.escape(phrase.casefold())}(?!\w)", text) for phrase in kind["phrases"])
    }


def is_similar(item, tender):
    """Say if a contract is the same kind of work as a tender. None when the data does not tell."""
    codes = [re.sub(r"\D", "", code) for code in item.get("cpv") or []]
    wanted = [re.sub(r"\D", "", str(code)) for code in tender["codes"]]
    if any(one[:3] == other[:3] for one in codes for other in wanted if len(one) >= 3):
        return True
    named = set(item.get("services") or []) | kinds_of_codes(codes)
    if named & tender["kinds"]:
        return True
    return False if named and tender["kinds"] else None
