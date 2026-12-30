"""Compare each rule in the buyer's documents with the records of a company.

Every result names the page of the rule and the company record it was compared with.
"pass" only means that the stated figure is met according to the company data. It is given
when every reasonable reading of the rule is met. "fail" is given when none is. All the rest,
and everything with missing data, is left to a person. Nothing here says that a company may bid.
"""

import re
from decimal import Decimal
from pathlib import Path

from tender_ai.extraction.requirements import describe
from tender_ai.matching.records import (
    certificates,
    contract_days,
    is_similar,
    kinds_of_codes,
    kinds_of_text,
)

NOTICE = "Compared with your company data only. Verify each point in the documents before you bid."
# What a result says. {0}, {1} stand for values, so that the web app can translate the sentence.
TEXTS = {
    "nothing": "The documents say that nothing is required",
    "cert_none": "No certificates are entered for your company",
    "cert_missing": "{0} is not among the certificates of your company",
    "cert_expired": "Your {0} ended on {1}",
    "cert_early": "Your {0} ends on {1}, before the offer deadline on {2}",
    "cert_no_end": "Your company has {0}, but its end date is not entered",
    "cert_no_scope": "Your {0} is valid until {1}, but its scope is not entered",
    "cert_scope": "Your {0} is valid until {1}, but its scope “{2}” may not cover this work",
    "cert_ok": "Your {0} is valid until {1} and its scope covers this kind of work",
    "soa_class": "Your {0} has a lower class than the {1} asked",
    "soa_ok": "Your {0} is valid until {1}",
    "work_none": "No past contracts are entered for your company",
    "work_other": "None of your past contracts is this kind of work",
    "work_old": "None of your similar contracts is in the period asked, since {0}",
    "work_ok": "Your similar contracts in the period: {0}, together {1}",
    "work_short": "Your similar contracts add up to {0}, less than the {1} asked",
    "work_small": "Your largest similar contract is {0}, less than the {1} asked",
    "work_few": "You have {0} similar contracts in the period, fewer than the {1} asked",
    "work_lots": "Your similar contracts add up to {0}: enough for some lots only ({1} to {2})",
    "work_share": "About {0} is asked, if it counts the whole contract. Your similar contracts: {1}",
    "work_check": "Contracts that may count: {0}, together {1}. Check which are similar and in the period",
    "turnover_none": "No yearly turnover is entered for your company",
    "turnover_years": "The turnover of {0} is not entered",
    "turnover_ok": "Your turnover in the period is {0}, at least the {1} asked",
    "turnover_short": "Your turnover in the period is {0}, less than the {1} asked",
    "turnover_lots": "Your turnover in the period is {0}: enough for some lots only ({1} to {2})",
    "turnover_check": "Your turnover in the period is {0}. Check how the {1} asked is counted",
    "turnover_specific": "Only turnover from this kind of work counts here. Your total is {0}",
    "turnover_share": "About {0} is asked, if it counts the whole contract. Your turnover in the period is {1}",
    "not_kept": "The company data does not hold this. Check it yourself",
}
# The classes of an Italian works qualification (SOA), lowest first.
CLASSES = ("I", "II", "III", "III BIS", "IV", "IV BIS", "V", "VI", "VII", "VIII")
SOA = re.compile(r"\b(O[GS])\s*-?\s*(\d{1,2})\b(?:.*?\b(VIII|VII|VI|V|IV|III|II|I)\b(\s*-?\s*bis)?)?", re.I)


def tender_facts(title="", codes=(), value=None, currency=None, published="", deadline="", today=""):
    """Collect what the comparison needs to know about a tender."""
    return {
        "codes": list(codes),
        "kinds": kinds_of_codes(codes) | kinds_of_text(title),
        "value": Decimal(str(value)) if value and (currency or "EUR") == "EUR" else None,
        "published": str(published or today)[:10],
        "deadline": str(deadline or "")[:10],
        "today": today,
    }


def compare(items, profile, tender):
    """Compare the rules found in the documents with a company. Penalties are left out."""
    results = []
    for item in items:
        check = CHECKS.get(item["kind"])
        if not check:
            continue
        if item.get("none"):
            status, text, values, records = "pass", "nothing", [], []
        else:
            status, text, values, records = check(item, profile, tender)
        results.append(
            {
                "kind": item["kind"],
                "title": item["title"],
                "asks": describe(item),
                # Certificates that only earn points do not keep anybody out.
                "optional": item.get("use") == "points",
                "status": status,
                "text": TEXTS[text],
                "values": values,
                "detail": fill(TEXTS[text], values),
                "records": records,
                "source": item["source"],
                "document": Path(item["source"]).name,
                "page": item["page"],
                "excerpt": item["excerpt"],
            }
        )
    return results


def count(results):
    """Count the results by status. Points for extra certificates are not counted."""
    found = dict.fromkeys(("pass", "fail", "review", "unknown"), 0)
    for result in results:
        if not result["optional"]:
            found[result["status"]] += 1
    return found


def _value(kind, value):
    return {"kind": kind, "value": str(value)}


def money_value(amount):
    return _value("money", amount)


def date_value(day):
    return _value("date", day)


def text_value(text):
    return _value("text", text)


def fill(text, values):
    """Put the values into a sentence, in plain English."""

    def write(value):
        return f"€{Decimal(value['value']):,.2f}" if value["kind"] == "money" else value["value"]

    return re.sub(r"\{(\d)\}", lambda match: write(values[int(match[1])]), text)


def _plain(text):
    return re.sub(r"\W", "", text).upper()


# Certificates


def _certificate_record(held):
    """Describe the certificate that a rule was compared with."""
    return {
        "type": "certificate",
        "name": held["name"],
        "until": held["expires"],
        "file": held.get("file", ""),
        "details": [text for key in ("scope", "issuer", "number") if (text := held.get(key))],
    }


def _dates(held, tender):
    """Return the result when the dates of a certificate already decide, or None."""
    record, name, end = [_certificate_record(held)], text_value(held["name"]), held["expires"]
    if not end:
        return "review", "cert_no_end", [name], record
    if end < tender["today"]:
        return "fail", "cert_expired", [name, date_value(end)], record
    if tender["deadline"] and end < tender["deadline"]:
        return "review", "cert_early", [name, date_value(end), date_value(tender["deadline"])], record
    return None


def _certificate(item, profile, tender):
    """Compare a certificate that the buyer asks for. It needs a last day and a scope to pass."""
    held = certificates(profile)
    if not held:
        return "unknown", "cert_none", [], []
    found = [one for one in held if _plain(item["title"]) in _plain(one["name"])]
    if not found:
        return "review", "cert_missing", [text_value(item["title"])], []
    # The one that is valid longest.
    best = max(found, key=lambda one: one["expires"] or "")
    if decided := _dates(best, tender):
        return decided
    values, record = [text_value(best["name"]), date_value(best["expires"])], [_certificate_record(best)]
    scope = best.get("scope", "").strip()
    if not scope:
        return "review", "cert_no_scope", values, record
    if not kinds_of_text(scope) & tender["kinds"]:
        return "review", "cert_scope", [*values, text_value(scope)], record
    return "pass", "cert_ok", values, record


def _soa_level(text):
    """Read "SOA OG1, class III BIS" as ("OG1", 3). The number is the place in CLASSES."""
    match = SOA.search(text)
    if not match or not match[3]:
        return None, None
    level = match[3].upper() + (" BIS" if match[4] else "")
    return f"{match[1].upper()}{int(match[2])}", CLASSES.index(level) if level in CLASSES else None


def _soa(item, profile, tender):
    """Compare a works qualification: the same category, and a class that is high enough."""
    held = certificates(profile)
    if not held:
        return "unknown", "cert_none", [], []
    category, wanted = _soa_level(item["title"])
    found = [(one, _soa_level(one["name"])[1]) for one in held if _soa_level(one["name"])[0] == category]
    found = [pair for pair in found if pair[1] is not None]
    if not category or wanted is None or not found:
        return "review", "cert_missing", [text_value(item["title"])], []
    best, level = max(found, key=lambda pair: pair[1])
    if level < wanted:
        # A class counts for a fifth more in some cases, and other companies can help.
        return (
            "review",
            "soa_class",
            [text_value(best["name"]), text_value(item["title"])],
            [_certificate_record(best)],
        )
    decided = _dates(best, tender)
    return decided or (
        "pass",
        "soa_ok",
        [text_value(best["name"]), date_value(best["expires"])],
        [_certificate_record(best)],
    )


# Past contracts


def _contract_record(item):
    """Describe the past contract that a rule was compared with."""
    return {
        "type": "contract",
        "name": item["title"],
        "from": item.get("start") or "",
        "until": item.get("end") or str(item["ended"]),
        "amount": str(item["amount_eur"]),
        "file": item.get("file", ""),
        "details": [text for text in (item.get("buyer"),) if text],
        "role": item.get("role", ""),
    }


def _years_back(day, years):
    """The same day some years earlier. The 29th of February becomes the 28th."""
    text = f"{int(day[:4]) - years}{day[4:]}"
    return text.replace("-02-29", "-02-28")


def _asked_years(item):
    match = re.fullmatch(r"last (\d+) years", item.get("period") or "")
    return int(match[1]) if match else None


def _similar_work(item, profile, tender):
    """Compare the past contracts with a rule about similar work.

    ``certain`` contracts count under every reading of the rule, ``possible`` ones only under some. A pass needs
    enough certain ones, and a fail means that even all possible ones are too little.
    """
    contracts = profile.get("past_contracts") or []
    if not contracts:
        return "unknown", "work_none", [], []
    similar = [(one, is_similar(one, tender)) for one in contracts]
    similar = [pair for pair in similar if pair[1] is not False]
    if not similar:
        return "fail", "work_other", [], [_contract_record(one) for one in contracts]

    # Certain contracts are the same kind of work and lie inside the period. Possible ones may count.
    years = _asked_years(item)
    since = _years_back(tender["published"], years) if years and tender["published"] else ""
    certain, possible = [], []
    for one, same in similar:
        start, earliest, latest = contract_days(one)
        if latest < since:
            continue
        possible.append(one)
        inside = (
            (earliest >= since and start is not None and start >= since) if since else not item.get("period")
        )
        if same and inside and one.get("role") != "subcontractor" and latest <= tender["today"]:
            certain.append(one)
    if not possible:
        return "fail", "work_old", [date_value(since)], [_contract_record(one) for one, _ in similar]

    records = [_contract_record(one) for one in possible]
    amount = lambda one: Decimal(str(one["amount_eur"]))  # noqa: E731
    total = sum(map(amount, possible))
    largest = max(map(amount, possible))
    unclear = ("review", "work_check", [text_value(len(possible)), money_value(total)], records)

    number = next(
        (int(m[1]) for note in item["notes"] if (m := re.match(r"at least (\d+) contract", note))), None
    )
    if number and len(possible) < number:
        return "fail", "work_few", [text_value(len(possible)), text_value(number)], records
    minimums = [Decimal(value) for value in item.get("amounts") or []]
    if item.get("share"):
        if not tender["value"]:
            return unclear
        # The clause can mean the value of one lot, so this is only an estimate.
        about = (Decimal(item["share"]) * tender["value"]).quantize(Decimal(1))
        return "review", "work_share", [money_value(about), money_value(total)], records
    enough = sum(map(amount, certain))
    good = (
        "pass",
        "work_ok",
        [text_value(len(certain)), money_value(enough)],
        [_contract_record(one) for one in certain],
    )
    if not minimums:
        return good if number and len(certain) >= number else unclear

    low, high = min(minimums), max(minimums)
    if total < low:
        return "fail", "work_short", [money_value(total), money_value(low)], records
    if number == 1 and largest < low:
        return "fail", "work_small", [money_value(largest), money_value(low)], records
    if low < high and total < high:
        return "review", "work_lots", [money_value(total), money_value(low), money_value(high)], records
    # The amount can be asked for all contracts together or for each one. Both must be met.
    if len([one for one in certain if amount(one) >= high]) >= (number or 1):
        return good
    return unclear


# Turnover


def _turnover(item, profile, tender):
    """Compare the yearly turnover with a rule, for the years that the rule names."""
    figures = {
        int(year): Decimal(str(amount))
        for year, amount in (profile.get("annual_turnover_eur_ex_vat") or {}).items()
        if str(year).isdigit()
    }
    if not figures:
        return "unknown", "turnover_none", [], []
    last = int(tender["published"][:4]) - 1
    best = re.fullmatch(r"best (\d+) of the last (\d+) years", item.get("period") or "")
    years = int(best[2]) if best else _asked_years(item) or 3
    wanted = [last - back for back in range(years)]
    missing = [year for year in wanted if year not in figures]
    records = [
        {"type": "turnover", "name": str(year), "amount": str(figures[year]), "file": "", "details": []}
        for year in wanted
        if year in figures
    ]
    if missing:
        text = ", ".join(map(str, sorted(missing)))
        return "review" if records else "unknown", "turnover_years", [text_value(text)], records

    keep, average = int(best[1]) if best else None, "average per year" in item["notes"]

    def add_up(chosen):
        amounts = sorted((figures[year] for year in chosen), reverse=True)[:keep]
        total = sum(amounts)
        return (total / len(amounts)).quantize(Decimal("0.01")) if average else total, min(amounts)

    total, lowest = add_up(wanted)
    if item.get("share"):
        if not tender["value"]:
            return "review", "turnover_check", [money_value(total), text_value(item["title"])], records
        about = (Decimal(item["share"]) * tender["value"]).quantize(Decimal(1))
        return "review", "turnover_share", [money_value(about), money_value(total)], records
    minimums = [Decimal(value) for value in item.get("amounts") or []]
    if not minimums:
        return "review", "turnover_check", [money_value(total), text_value(item["title"])], records
    low, high = min(minimums), max(minimums)
    # Early in the year the last accounts may not be approved, and buyers then count one year earlier.
    earlier = [year - 1 for year in wanted]
    other = add_up(earlier)[0] if all(year in figures for year in earlier) else total
    if min(total, other) < low <= max(total, other):
        return "review", "turnover_check", [money_value(total), money_value(low)], records
    if total < low:
        return "fail", "turnover_short", [money_value(total), money_value(low)], records
    # The turnover of one kind of work cannot be more than the total, so only a shortfall is certain.
    if re.search(r"fatturato\s+(?:minimo\s+)?specific|settore\s+di\s+attivit", item["excerpt"], re.I):
        return "review", "turnover_specific", [money_value(total)], records
    if total < high:
        return "review", "turnover_lots", [money_value(total), money_value(low), money_value(high)], records
    # Without a stated period, or when each year must reach the amount, the total proves nothing.
    together = best or average
    if item.get("period") and other >= high and (together or lowest >= high):
        return "pass", "turnover_ok", [money_value(total), money_value(high)], records
    return "review", "turnover_check", [money_value(total), money_value(high)], records


def _not_kept(_item, _profile, _tender):
    return "unknown", "not_kept", [], []


CHECKS = {
    "turnover": _turnover,
    "similar_work": _similar_work,
    "certificate": _certificate,
    "soa": _soa,
    "registration": _not_kept,
    "insurance": _not_kept,
}


def compare_with_tender(result, facts, profile, today):
    """Compare the rules of one result of the matching engine, given the official facts of the tender."""
    tender = tender_facts(
        title=result["title"],
        codes=result.get("codes") or (),
        value=facts.get("estimated_value"),
        currency=facts.get("currency"),
        published=result.get("publication_date"),
        deadline=facts.get("deadline_at") or result.get("deadline"),
        today=today,
    )
    return compare(result.get("rules") or [], profile, tender)
