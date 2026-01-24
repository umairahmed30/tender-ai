"""Surface eligibility clauses that cannot be decided automatically."""

import re
from pathlib import Path

from tender_ai.database.notices import rome_now
from tender_ai.extraction.requirements import cached_requirements, describe
from tender_ai.matching.services import valid_certificates

ELIGIBILITY = re.compile(
    r"fatturato (?:globale|minimo|specifico)|iscrizione (?:nel|al) registro"
    r"|iscritt[oa] (?:nel|al) registro delle imprese|iscrizione in un registro commerciale"
    r"|requisiti di idoneità (?:tecnico )?professionale|aver (?:eseguito|svolto)"
    r"|minimum (?:annual )?turnover|must (?:have|hold|be registered)"
    r"|eligibility (?:criteria|requirements)|certificazion[ei]|ISO \d{4,5}",
    re.I,
)
TOC = re.compile(r"\.{4,}")


def _stated_rules(pages, profile, today):
    """List the rules found in the documents, naming certificates missing from the profile."""
    items = [
        item
        for item in cached_requirements(pages)
        if item["kind"] in ("similar_work", "insurance", "registration", "soa")
        or item.get("use") == "required"
    ]
    if not items:
        return None
    detail = "Check these rules: " + "; ".join(f"{item['title']} ({describe(item)})" for item in items) + "."
    valid, expired = valid_certificates(profile, today)
    held = re.sub(r"\W", "", " ".join(valid)).upper()
    needed = [item["title"] for item in items if item["kind"] == "certificate"]
    missing = [name for name in needed if re.sub(r"\W", "", name).upper() not in held]
    if missing:
        detail += " Required but not in the profile: " + ", ".join(missing) + "."
    if valid:
        detail += " Declared certifications: " + ", ".join(valid) + "."
    if expired:
        detail += " Expired certifications: " + ", ".join(expired) + "."
    evidence = [
        {
            "source": item["source"],
            "page": item["page"],
            "excerpt": item["excerpt"],
            "label": f"{Path(item['source']).name}, p. {item['page']}",
        }
        for item in items[:8]
    ]
    return {"name": "eligibility", "status": "review", "detail": detail, "evidence": evidence}


def eligibility_signal(pages, profile, today=None):
    """Return eligibility excerpts for human review.

    Only the supported turnover clause has an automatic check. Other
    eligibility conditions depend on the lot, the bidder and the full
    instructions, so this signal is advisory and never passes automatically.
    """
    pages = list(pages or [])
    if not pages:
        return {
            "name": "eligibility",
            "status": "unknown",
            "detail": "Documents are not indexed, so eligibility was not checked.",
            "evidence": [],
        }

    if signal := _stated_rules(pages, profile, today or rome_now()[:10]):
        return signal

    evidence = []
    seen = set()
    for path, page, text in pages:
        for line in str(text).splitlines():
            clean = " ".join(line.split())
            if not clean or TOC.search(clean) or not ELIGIBILITY.search(clean):
                continue
            key = (str(path), page, clean[:80])
            if key in seen:
                continue
            seen.add(key)
            evidence.append(
                {
                    "source": str(path),
                    "page": page,
                    "excerpt": clean[:320],
                    "label": f"{Path(str(path)).name}, p. {page}",
                }
            )
            if len(evidence) >= 5:
                break
        if len(evidence) >= 5:
            break

    if not evidence:
        return {
            "name": "eligibility",
            "status": "unknown",
            "detail": "No eligibility clauses found in indexed pages; this does not prove that none apply.",
            "evidence": [],
        }

    detail = "Eligibility clauses found; check which requirements apply to this bidder and lot."
    valid, _ = valid_certificates(profile, today or rome_now()[:10])
    if valid:
        detail += " Declared certifications: " + ", ".join(valid) + "."
    return {"name": "eligibility", "status": "review", "detail": detail, "evidence": evidence}
