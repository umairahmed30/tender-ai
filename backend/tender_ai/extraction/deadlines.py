"""Keep document evidence separate from dates supplied by the saved notice."""

import re
from datetime import date


def notice_dates(values):
    """Collect unique submission dates from the notice for comparison."""
    result = set()
    for raw in values:
        if not isinstance(raw, str):
            continue
        try:
            result.add(date.fromisoformat(raw[:10]).isoformat())
        except ValueError:
            continue
    return sorted(result)


def referral(documents):
    """Identify explicit instructions that explain why no date was found."""
    for doc in documents:
        for page in doc["pages"]:
            text = " ".join(page["text"].split())
            for match in re.finditer(
                r"(?:offerta (?:deve|dovrà) pervenire|devono inviare|bid deadline|submission deadline)"
                r"[^.;]{0,200}",
                text,
                re.I,
            ):
                excerpt = match[0]
                if re.search(r"chiariment|question", excerpt, re.I):
                    continue
                if re.search(r"_{3,}|\.{4,}", excerpt):
                    reason = "blank"
                elif re.search(
                    r"(?:indicat|fissat|stabilit|shown|specified).{0,45}(?:piattaforma|portal|sater|empulia|platform)",
                    excerpt,
                    re.I,
                ):
                    reason = "portal"
                elif re.search(
                    r"(?:indicat|fissat|stabilit|shown|specified).{0,35}(?:bando|notice)", excerpt, re.I
                ):
                    reason = "notice"
                else:
                    continue
                return dict(reason=reason, evidence=excerpt, source=doc["path"], page=page["number"])
    return None


def deadline_summary(matches, ted_dates, documents):
    """Compare document deadlines with TED dates and flag conflicts."""
    notice = notice_dates(ted_dates)
    values = sorted({m["value"] for m in matches})
    days = {v[:10] for v in values}
    times = {v[11:] for v in values if len(v) > 10}
    info = dict(document_values=values, ted_dates=notice, review=True)
    if not matches:
        info["status"] = "ted_only" if notice else "missing"
        info["referral"] = referral(documents)
        return info
    if len(days) > 1 or len(times) > 1 or (notice and days != set(notice)):
        info["status"] = "review"
    else:
        info["status"] = "same_date" if notice else "document_only"
        info["review"] = not times or any(m.get("review", False) for m in matches)
    return info


def deadline_hint(summary):
    """Explain where to look when a submission date is missing."""
    ref = summary.get("referral")
    if not ref:
        return "No submission date identified in the files checked."
    return {
        "blank": "The buyer left a deadline field blank.",
        "portal": "The buyer directs bidders to the portal for the deadline.",
        "notice": "The instructions refer to a separate tender notice for the deadline.",
    }[ref["reason"]]


MONTHS = {
    name: i
    for names in (
        "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre",
        "january february march april may june july august september october november december",
    )
    for i, name in enumerate(names.split(), 1)
}
MONTH = "|".join(MONTHS)
DATE = re.compile(
    r"\b(\d{1,2} (?:"
    + MONTH
    + r") \d{4}|\d{4} *[-/.] *\d{1,2} *[-/.] *\d{1,2}|\d{1,2} *[-/.] *\d{1,2} *[-/.] *\d{4})\b"
    r"(?:[ ,T–-]*(?:alle ore|ore|at|time:?)? *([01]?\d|2[0-3]) *[:.] *([0-5]\d)\b)?",
    re.I,
)


def normalize_date(match, label):
    """Convert a date match to a consistent format for comparison."""
    parts = re.split(r" *[-/.] *| +", match[1].lower())
    parts[1] = MONTHS.get(parts[1], parts[1])
    if len(parts[0]) != 4:
        parts.reverse()
    try:
        value = date(*map(int, parts)).isoformat()
    except ValueError:
        return None
    else:
        if match[2]:
            value += f" {int(match[2]):02}:{match[3]}"
        elif before := re.search(
            r"ore ([01]?\d|2[0-3]) *[:.] *([0-5]\d) (?:del |di )?(?:giorno )?$", label, re.I
        ):
            value += f" {int(before[1]):02}:{before[2]}"
        return value
