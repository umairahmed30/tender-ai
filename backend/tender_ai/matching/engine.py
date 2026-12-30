"""Evaluate tenders against a company profile with explainable signals.

The engine combines service aliases, CPV prefixes, place of performance,
deadline status and supported turnover clauses. Each signal is reported as
pass, fail, review, unknown or not applicable, with citations where a document
page supports the decision.
"""

import json
import re
import unicodedata
from datetime import date
from functools import lru_cache
from html import unescape
from pathlib import Path

from tender_ai.database.notices import buyer_files, latest_deadlines, repeated, rome_now
from tender_ai.database.pages import read_pages
from tender_ai.extraction.requirements import cached_requirements, pages_key
from tender_ai.extraction.saved_rules import load_rules, try_save_rules
from tender_ai.matching.eligibility import eligibility_signal
from tender_ai.matching.services import (
    notice_deadlines,
    notice_text,
    service_evidence,
    validate_profile,
)
from tender_ai.matching.turnover import turnover_signal

WEIGHTS = {
    "services": 35,
    "cpv": 30,
    "turnover": 15,
    "region": 10,
    "deadline": 5,
    "eligibility": 5,
}
CREDIT = {"pass": 1.0, "review": 0.5, "unknown": 0.25, "fail": 0.0}
DECISION_ORDER = {
    "shortlist": 0,
    "review": 1,
    "reject": 2,
    "outside_region": 3,
    "ineligible": 3,
    "expired": 4,
}


def normalize_name(text):
    """Strip accents and punctuation for conservative region comparisons."""
    text = unicodedata.normalize("NFKD", unescape(str(text or "")))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


NUTS_REGIONS = {
    "ITC1": "Piemonte",
    "ITC2": "Valle d'Aosta/Vallée d'Aoste",
    "ITC3": "Liguria",
    "ITC4": "Lombardia",
    "ITH1": "Provincia Autonoma di Bolzano/Bozen",
    "ITH2": "Provincia Autonoma di Trento",
    "ITH3": "Veneto",
    "ITH4": "Friuli-Venezia Giulia",
    "ITH5": "Emilia-Romagna",
    "ITI1": "Toscana",
    "ITI2": "Umbria",
    "ITI3": "Marche",
    "ITI4": "Lazio",
    "ITF1": "Abruzzo",
    "ITF2": "Molise",
    "ITF3": "Campania",
    "ITF4": "Puglia",
    "ITF5": "Basilicata",
    "ITF6": "Calabria",
    "ITG1": "Sicilia",
    "ITG2": "Sardegna",
}
# Codes that name no region: the whole country, or anywhere at all.
WHOLE_COUNTRY = {"IT", "ITA", "ANYW", "ANYW-EEA", "ANYW-CEA"}
CANONICAL = {normalize_name(name): name for name in NUTS_REGIONS.values()}
REGION_ALIASES = {
    "trentino alto adige": [
        normalize_name("Provincia Autonoma di Bolzano/Bozen"),
        normalize_name("Provincia Autonoma di Trento"),
    ],
    "trentino": [
        normalize_name("Provincia Autonoma di Bolzano/Bozen"),
        normalize_name("Provincia Autonoma di Trento"),
    ],
    "alto adige": [normalize_name("Provincia Autonoma di Bolzano/Bozen")],
    "south tyrol": [normalize_name("Provincia Autonoma di Bolzano/Bozen")],
    "valle d aosta": [normalize_name("Valle d'Aosta/Vallée d'Aoste")],
    "aosta valley": [normalize_name("Valle d'Aosta/Vallée d'Aoste")],
    "friuli": [normalize_name("Friuli-Venezia Giulia")],
    "emilia": [normalize_name("Emilia-Romagna")],
    "rome": [normalize_name("Lazio")],
    "milan": [normalize_name("Lombardia")],
    "naples": [normalize_name("Campania")],
    "turin": [normalize_name("Piemonte")],
    "florence": [normalize_name("Toscana")],
    "venice": [normalize_name("Veneto")],
    "bologna": [normalize_name("Emilia-Romagna")],
    "palermo": [normalize_name("Sicilia")],
    "bari": [normalize_name("Puglia")],
}


def field_list(source):
    """Return a flat list of strings from TED scalars, lists or language maps."""
    if source is None:
        return []
    if isinstance(source, str):
        text = source.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                return field_list(json.loads(text))
            except ValueError:
                pass
        return [text]
    if isinstance(source, dict):
        items = []
        for value in source.values():
            items.extend(field_list(value))
        return items
    if isinstance(source, (list, tuple, set)):
        items = []
        for value in source:
            items.extend(field_list(value))
        return items
    return [str(source)]


def cpv_digits(value):
    """Normalize a CPV code or prefix to digits without the check digit."""
    base = re.split(r"[-–—]", str(value).strip())[0]
    digits = re.sub(r"\D", "", base)
    return digits[:8]


def notice_cpvs(tender):
    """Collect normalized CPV codes from the tender row and saved notice."""
    notice = tender.get("notice") or {}
    codes = []
    for source in (tender.get("cpv"), notice.get("classification-cpv"), notice.get("cpv")):
        for item in field_list(source):
            code = cpv_digits(item)
            if len(code) >= 3 and code not in codes:
                codes.append(code)
    return codes


def notice_place_codes(tender):
    """Collect NUTS place-of-performance codes from the row and saved notice."""
    notice = tender.get("notice") or {}
    codes = []
    for source in (tender.get("place"), notice.get("place-of-performance"), notice.get("place")):
        for item in field_list(source):
            code = str(item).strip().upper()
            known = code in WHOLE_COUNTRY or re.fullmatch(r"[A-Z]{2,3}[A-Z0-9]{0,4}", code)
            if known and code not in codes:
                codes.append(code)
    return codes


def region_names(codes):
    """Expand NUTS codes to Italian region names where a mapping is known."""
    names = []
    for code in codes:
        name = NUTS_REGIONS.get(code[:4])
        if name and name not in names:
            names.append(name)
    return names


def services_signal(profile, title, notice):
    """Check service aliases against the notice title and translations."""
    evidence = service_evidence(title, notice, profile["services"])
    if evidence:
        return {
            "name": "services",
            "status": "pass",
            "detail": "Matched services: " + "; ".join(evidence) + ".",
            "evidence": evidence,
        }
    return {
        "name": "services",
        "status": "fail",
        "detail": "No service alias matched the notice title.",
        "evidence": [],
    }


def cpv_signal(profile, tender):
    """Check CPV prefixes against codes saved for the notice."""
    prefixes = profile.get("cpv_prefixes") or []
    if not prefixes:
        return {
            "name": "cpv",
            "status": "not_applicable",
            "detail": "No CPV prefixes in the profile.",
            "evidence": [],
        }
    normalized = [(prefix, cpv_digits(prefix)) for prefix in prefixes]
    normalized = [(prefix, digits) for prefix, digits in normalized if len(digits) >= 2]
    codes = notice_cpvs(tender)
    if not codes:
        return {
            "name": "cpv",
            "status": "unknown",
            "detail": "No CPV code saved for this notice.",
            "evidence": [],
        }
    matched = [(code, prefix) for code in codes for prefix, digits in normalized if code.startswith(digits)]
    if matched:
        code, prefix = matched[0]
        return {
            "name": "cpv",
            "status": "pass",
            "detail": f"Notice CPV {code} matches profile prefix {prefix}.",
            "evidence": codes,
        }
    return {
        "name": "cpv",
        "status": "fail",
        "detail": f"Notice CPV {', '.join(codes)} does not match profile prefixes {', '.join(prefixes)}.",
        "evidence": codes,
    }


def region_signal(profile, tender, title, buyer, notice):
    """Compare the profile's regions with NUTS data and notice text."""
    regions = profile.get("regions") or []
    if not regions:
        return {
            "name": "region",
            "status": "not_applicable",
            "detail": "No regions in the profile.",
            "evidence": [],
        }

    codes = notice_place_codes(tender)
    names = region_names(codes)
    names_normalized = {normalize_name(name) for name in names}
    # Buyer location and tender title cannot override a stated place of performance.
    text = normalize_name(" ".join([title, buyer, notice_text(title, notice)])) if not codes else ""

    matches = []
    unrecognized = []
    for region in regions:
        norm = normalize_name(region)
        code = str(region).strip().upper()
        targets = []
        recognized = True
        raw_prefix = None
        if norm in CANONICAL:
            targets = [norm]
        elif norm in REGION_ALIASES:
            targets = REGION_ALIASES[norm]
        elif re.fullmatch(r"IT[A-Z]\d{1,2}", code):
            name = NUTS_REGIONS.get(code[:4])
            if name:
                targets = [normalize_name(name)]
            else:
                raw_prefix = code
        else:
            recognized = False
            targets = [norm]

        matched = bool(raw_prefix and any(place.startswith(raw_prefix) for place in codes))
        if targets and any(target in names_normalized for target in targets):
            matched = True
        terms = targets if recognized else [norm]
        if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) for term in terms if term):
            matched = True
        if matched:
            matches.append(region)
        elif not recognized:
            unrecognized.append(region)

    description = ", ".join(names + codes) if (names or codes) else "unknown"
    if matches:
        return {
            "name": "region",
            "status": "pass",
            "detail": f"Region matched: {', '.join(matches)} (notice place: {description}).",
            "evidence": codes,
        }
    if codes and WHOLE_COUNTRY.issuperset(codes):
        return {
            "name": "region",
            "status": "review",
            "detail": f"The notice names no region ({description}); check where the work is.",
            "evidence": codes,
        }
    if codes or names:
        if unrecognized and len(unrecognized) == len(regions):
            return {
                "name": "region",
                "status": "review",
                "detail": (
                    f"Could not confirm region aliases {', '.join(unrecognized)} "
                    f"in notice place data ({description})."
                ),
                "evidence": codes,
            }
        return {
            "name": "region",
            "status": "fail",
            "detail": f"Notice place ({description}) is outside profile regions ({', '.join(regions)}).",
            "evidence": codes,
        }
    return {
        "name": "region",
        "status": "unknown",
        "detail": "No place-of-performance data saved for this notice.",
        "evidence": [],
    }


def deadline_signal(notice, today):
    """Check whether the latest saved deadline is still open."""
    days = notice_deadlines(notice)
    if not days:
        return {
            "name": "deadline",
            "status": "unknown",
            "detail": "No deadline saved in the notice.",
            "evidence": [],
        }
    latest = days[-1]
    if latest >= today:
        return {
            "name": "deadline",
            "status": "pass",
            "detail": f"Saved deadline: {latest}.",
            "evidence": days,
        }
    return {
        "name": "deadline",
        "status": "fail",
        "detail": f"Saved deadline passed: {latest}.",
        "evidence": days,
    }


def evaluate_notice(tender, profile, pages=(), today=None):
    """Evaluate one tender dictionary and return an explainable result."""
    validate_profile(profile)
    today_text = today.isoformat() if isinstance(today, date) else (today or rome_now()[:10])
    notice = tender.get("notice") or {}
    title = unescape(tender.get("title") or "")
    buyer = unescape(tender.get("buyer") or "")
    signals = [
        services_signal(profile, title, notice),
        cpv_signal(profile, tender),
        region_signal(profile, tender, title, buyer, notice),
        turnover_signal(profile, pages, tender.get("publication_date")),
        eligibility_signal(pages, profile, today_text),
        deadline_signal(notice, today_text),
    ]
    for signal in signals:
        signal["weight"] = WEIGHTS[signal["name"]]

    applicable = [signal for signal in signals if signal["status"] != "not_applicable"]
    total_weight = sum(signal["weight"] for signal in applicable)
    points = sum(signal["weight"] * CREDIT[signal["status"]] for signal in applicable)
    score = round(100 * points / total_weight) if total_weight else 0

    by_name = {signal["name"]: signal for signal in signals}
    relevant = by_name["services"]["status"] == "pass" or by_name["cpv"]["status"] == "pass"
    if not relevant:
        decision = "reject"
    elif by_name["deadline"]["status"] == "fail":
        decision = "expired"
    elif by_name["turnover"]["status"] == "fail":
        decision = "ineligible"
    elif by_name["region"]["status"] == "fail":
        decision = "outside_region"
    elif by_name["cpv"]["status"] == "fail":
        decision = "review"
    elif score >= 50:
        decision = "shortlist"
    else:
        decision = "review"

    days = notice_deadlines(notice)
    reasons = [
        f"{signal['name']}: {signal['detail']}" for signal in signals if signal["status"] != "not_applicable"
    ]
    return {
        "tender_id": tender.get("tender_id"),
        "title": title,
        "buyer": buyer,
        "publication_date": tender.get("publication_date"),
        "deadline": days[-1] if days else None,
        "score": score,
        "decision": decision,
        "signals": signals,
        "reasons": reasons,
        "documents": tender.get("documents", 0),
    }


def is_relevant(tender, profile):
    """Say whether the title or the CPV code matches the company's line of work."""
    title = unescape(tender.get("title") or "")
    return (
        services_signal(profile, title, tender.get("notice") or {})["status"] == "pass"
        or cpv_signal(profile, tender)["status"] == "pass"
    )


@lru_cache(maxsize=32)
def read_notices(path):
    """Load one saved TED response once and index notices by publication number."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return {
        item.get("publication-number"): item
        for item in payload.get("notices", [])
        if isinstance(item, dict) and item.get("publication-number")
    }


def evaluate_database(
    db, profile, *, tender_id=None, today=None, pages=None, read_rejected=True, with_rules=False
):
    """Evaluate stored tenders and return results sorted by priority and score.

    Reading documents is slow. With ``read_rejected=False`` they are read only for
    tenders in the company's line of work: use it when rejected ones are not shown,
    because their document signals are then not filled in. Decisions stay the same.
    ``with_rules`` adds the rules found in the documents and the CPV codes.
    """
    validate_profile(profile)
    columns = {row[1] for row in db.execute("PRAGMA table_info(tenders)")}
    cpv_expr = "cpv_codes" if "cpv_codes" in columns else "NULL"
    place_expr = "place_of_performance" if "place_of_performance" in columns else "NULL"
    query = (
        "SELECT tender_id, title, buyer, publication_date, raw_path, local_paths, "
        f"{cpv_expr}, {place_expr} FROM tenders"
    )
    params = ()
    if tender_id:
        query += " WHERE tender_id = ?"
        params = (tender_id,)
    query += " ORDER BY publication_date DESC"
    if pages is None:
        saved = load_rules(db)
        has_pages = db.execute("SELECT 1 FROM sqlite_master WHERE name='document_pages'").fetchone()
    unsaved = {}

    latest = latest_deadlines(db)
    hidden = set() if tender_id else repeated(db)
    results = []
    for row in db.execute(query, params).fetchall():
        tid, title, buyer, publication_date, raw_path, local_paths, cpv, place = row
        if tid in hidden:
            continue
        notice = {}
        if raw_path:
            notice = read_notices(str(raw_path)).get(tid, {})
        if latest.get(tid):
            # A later version of the notice may have moved the deadline.
            notice = {**notice, "deadline-receipt-tender-date-lot": latest[tid]}
        try:
            document_count = len(buyer_files(json.loads(local_paths or "[]")))
        except (TypeError, ValueError):
            document_count = 0
        tender = {
            "tender_id": tid,
            "title": title,
            "buyer": buyer,
            "publication_date": publication_date,
            "notice": notice,
            "cpv": cpv,
            "place": place,
            "documents": document_count,
        }
        text = ()
        if read_rejected or is_relevant(tender, profile):
            if pages is not None:
                text = pages.get(tid, [])
            elif has_pages:
                text = read_pages(db, tid)
                if text and saved.get(tid) != pages_key(text):
                    unsaved[tid] = text
        result = evaluate_notice(tender, profile, text, today)
        if with_rules:
            result["rules"] = cached_requirements(text) if text else []
            result["codes"] = notice_cpvs(tender)
        results.append(result)
    try_save_rules(db, unsaved)
    results.sort(
        key=lambda item: (
            DECISION_ORDER.get(item["decision"], 9),
            -item["score"],
            item["deadline"] or "9999-12-31",
            item["tender_id"] or "",
        )
    )
    return results


def summarize(results):
    """Count results by decision label."""
    counts = {}
    for item in results:
        counts[item["decision"]] = counts.get(item["decision"], 0) + 1
    return counts
