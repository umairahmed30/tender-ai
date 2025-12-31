"""Turnover comparison for the best three of five preceding years."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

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


def turnover_signal(profile, pages, publication_date):
    """Return a pass/fail/review/unknown signal for the turnover rule."""
    pages = list(pages or [])
    requirement = parse_requirement(pages)
    if requirement["status"] == "unknown":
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
