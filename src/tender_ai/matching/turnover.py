"""Turnover comparison for the best three of five preceding years."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from tender_ai.extraction.requirements import cached_requirements, describe

# Deliberately narrow: only clauses stating the supported five-year rule and a
# single euro minimum are interpreted. Other wordings stay open for review.
REQUIREMENT = re.compile(
    r"fatturato globale maturato nei migliori tre anni degli ultimi cinque "
    r"precedenti a quello in cui è stata pubblicata la gara almeno pari (?:a )?€\s*"
    r"(\d{1,3}(?:\.\d{3})*,\d{2}) IVA esclusa",
    re.I,
)


def best_three(history, year):
    """Return the three largest amounts with years, validating all five."""
    try:
        figures = [(Decimal(str(history[str(y)])), y) for y in range(year - 5, year)]
        if any(not amount.is_finite() or amount < 0 for amount, _ in figures):
            raise ValueError
    except (TypeError, KeyError, ValueError, InvalidOperation) as exc:
        raise ValueError("Five valid annual amounts are required") from exc
    return sorted(figures, reverse=True)[:3]


def parse_requirement(pages):
    """Find supported turnover clauses in ``(path, page, text)`` rows.

    Returns status ``found`` with the single minimum, ``conflict`` when the
    saved documents quote different amounts, or ``unknown`` when no supported
    clause appears.
    """
    clauses = []
    for path, page, text in pages:
        flat = " ".join(str(text).split())
        for match in REQUIREMENT.finditer(flat):
            minimum = Decimal(match[1].replace(".", "").replace(",", "."))
            start = max(0, match.start() - 60)
            excerpt = flat[start : match.end() + 40].strip()
            clauses.append(
                {
                    "minimum": minimum,
                    "source": str(path),
                    "page": page,
                    "excerpt": excerpt,
                }
            )
    if not clauses:
        return {"status": "unknown", "clauses": []}
    values = {clause["minimum"] for clause in clauses}
    if len(values) > 1:
        return {"status": "conflict", "clauses": clauses}
    return {
        "status": "found",
        "minimum": next(iter(values)),
        "clause": clauses[0],
        "clauses": clauses,
    }


def citation(path, page):
    """Short human-readable citation for a source page."""
    return f"{Path(str(path)).name}, p. {page}"


def _other_wording(profile, pages, publication_date):
    """Compare turnover rules written in other ways.

    These are read less strictly, and companies can bid together, so a shortfall
    asks for review instead of ruling the tender out.
    """
    items = [item for item in cached_requirements(pages) if item["kind"] == "turnover"]
    if not items:
        return None
    signal = {
        "name": "turnover",
        "status": "review",
        "detail": "Check the turnover rule: " + "; ".join(describe(item) for item in items) + ".",
        "evidence": [
            {
                "source": item["source"],
                "page": item["page"],
                "excerpt": item["excerpt"],
                "label": citation(item["source"], item["page"]),
            }
            for item in items
        ],
    }
    if all(item.get("none") for item in items):
        return {**signal, "status": "pass", "detail": "The documents say that no turnover is required."}
    item = items[0]
    comparable = (
        len(items) == 1
        and item.get("amounts")
        and item["period"] == "best 3 of the last 5 years"
        and "medio" not in item["excerpt"].lower()
        and not item["title"].endswith("premiums")
    )
    if not comparable:
        return signal
    try:
        best = best_three(profile["annual_turnover_eur_ex_vat"], int(str(publication_date)[:4]))
    except (KeyError, TypeError, ValueError):
        return signal
    total = sum(amount for amount, _ in best)
    lowest, highest = (pick(Decimal(value) for value in item["amounts"]) for pick in (min, max))
    if total >= highest:
        return {
            **signal,
            "status": "pass",
            "detail": f"Minimum €{highest:,.2f}; profile best three years = €{total:,.2f}.",
        }
    if total >= lowest:
        detail = f"Enough for some lots only: minimums €{lowest:,.2f} to €{highest:,.2f}"
    else:
        detail = f"May not qualify alone: minimum €{lowest:,.2f}"
    return {
        **signal,
        "detail": f"{detail}; profile best three years = €{total:,.2f}. A joint bid may be possible.",
    }


def turnover_signal(profile, pages, publication_date):
    """Return a pass/fail/review/unknown signal for the turnover rule."""
    pages = list(pages or [])
    requirement = parse_requirement(pages)
    if requirement["status"] == "unknown":
        if other := _other_wording(profile, pages, publication_date):
            return other
        detail = (
            "No supported turnover clause found in indexed documents."
            if pages
            else "Documents are not indexed, so turnover was not checked."
        )
        return {
            "name": "turnover",
            "status": "unknown",
            "detail": detail,
            "evidence": [],
        }
    if requirement["status"] == "conflict":
        amounts = ", ".join(sorted({f"€{c['minimum']:,.2f}" for c in requirement["clauses"]}))
        citations = [
            {
                "source": clause["source"],
                "page": clause["page"],
                "excerpt": clause["excerpt"],
                "label": citation(clause["source"], clause["page"]),
            }
            for clause in requirement["clauses"]
        ]
        return {
            "name": "turnover",
            "status": "review",
            "detail": f"Conflicting turnover minimums found ({amounts}); check the cited clauses.",
            "evidence": citations,
        }

    clause = requirement["clause"]
    minimum = requirement["minimum"]
    evidence = [
        {
            "source": clause["source"],
            "page": clause["page"],
            "excerpt": clause["excerpt"],
            "label": citation(clause["source"], clause["page"]),
        }
    ]
    try:
        year = int(str(publication_date)[:4])
        best = best_three(profile["annual_turnover_eur_ex_vat"], year)
    except (KeyError, TypeError, ValueError):
        return {
            "name": "turnover",
            "status": "review",
            "detail": (
                f"Minimum €{minimum:,.2f} excluding VAT found, but the profile needs five valid "
                "turnover years before publication."
            ),
            "evidence": evidence,
        }

    total = sum(amount for amount, _ in best)
    status = "pass" if total >= minimum else "fail"
    breakdown = " + ".join(f"€{amount:,.2f} ({year})" for amount, year in best)
    detail = (
        f"Minimum €{minimum:,.2f} excluding VAT; profile best three = {breakdown} = €{total:,.2f}. "
        f"Source: {citation(clause['source'], clause['page'])}."
    )
    return {"name": "turnover", "status": status, "detail": detail, "evidence": evidence}
