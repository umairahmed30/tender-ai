"""Follow notices that extend, suspend or restart a tender.

Buyers rarely reissue the full instructions when a deadline moves. They publish
a short notice instead, so the main document keeps showing the old date. This
module reads those notices and reports each new deadline with its source page.
It adds information for a reviewer and never replaces an extracted deadline.
"""

import re

from tender_ai.database.notices import NOTICE_FILE
from tender_ai.extraction.deadlines import DATE, normalize_date

# Longer files are full instructions, which mention extensions as a general rule.
MAX_NOTICE_PAGES = 4
OPENING_CHARS = 1800
# An announcement states its purpose early. A call for tenders does not.
ANNOUNCEMENT_CHARS = 700

CHANGE = re.compile(
    r"(?:prorog|posticip|differi|slittament|ridetermin|nuov[oi]\b)\w*[^.;]{0,80}\b(?:termin|scadenz|data\b|date\b)"
    r"|\b(?:termin|scadenz)\w*[^.;]{0,160}\b(?:prorogat|posticipat|differit|rideterminat|modificat|estes)",
    re.I,
)
OFFER_DEADLINE = re.compile(
    r"\b(?:termin\w*|scadenza|data)\b(?:(?!\d{4})[^;:]){0,90}?"
    r"(?:presentazion\w*|ricezione|inserimento|invio|consegna|caricamento)(?:(?!\d{4})[^;:]){0,40}?\boffert[ae]\b",
    re.I,
)
# Words between the label and the date that show the date belongs to something else.
OTHER_EVENT = re.compile(r"chiariment|quesit|sopralluog|apertura|sedut|risposta|pubblicat", re.I)
NEW_SENTENCE = re.compile(r"[a-zà-ù)]\.\s+[A-ZÀ-Ü]")
EARLIER = re.compile(r"originari|fissat|stabilend|stabilit|preceden|indett|coincid", re.I)
LATER = re.compile(r"\bnuov[oaie]\b|prorogat|posticipat|differit|rideterminat|estes[oa]", re.I)
UNCHANGED = re.compile(r"\brest[ai]\b|conferm|invariat|immutat", re.I)
SUSPENDED = re.compile(
    r"avviso di sospensione|procedura[^.;]{0,60}\bè sospesa|\bsospensione\b[^.;]{0,30}\b(?:gara|procedura|termini)"
    r"|non tener conto del termine",
    re.I,
)
RESTARTED = re.compile(
    r"ripristino (?:della )?(?:gara|procedura)|viene ripristinata|riattivazione disposta", re.I
)
ISSUED = re.compile(r"(?:\bData:|Firmato il|\b[A-ZÀ-Ü][\w'’]+(?: [A-Z][\w'’]+)?,(?: l[ìi])?)\s*$")


def _issued(pages):
    """Find when the notice was signed, using the latest signature or place-and-date line."""
    found = []
    for page in pages:
        text = " ".join(page["text"].split())
        for match in DATE.finditer(text):
            if ISSUED.search(text[max(0, match.start() - 40) : match.start()]):
                value = normalize_date(match, "")
                if value:
                    found.append(value[:10])
    return max(found, default=None)


def _leading_date(line):
    """Read lists that print the date first, such as '11/01/2027 deadline for offers'."""
    match = re.match(r"^\W*", line)
    date = DATE.match(line, match.end())
    if date and OFFER_DEADLINE.match(line[date.end() :].lstrip(" -–:")) and not DATE.search(line, date.end()):
        return date
    return None


def _page_deadlines(text):
    """Return (new values, earlier values) stated for the offer deadline on one page."""
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    leading = [(line, date) for line in lines if (date := _leading_date(line))]
    if leading:
        return [(normalize_date(date, ""), line) for line, date in leading], []
    flat = " ".join(lines)
    new, earlier = [], []
    for label in OFFER_DEADLINE.finditer(flat):
        first = DATE.search(flat, label.end())
        if not first or first.start() - label.end() > 200:
            continue
        between = flat[label.end() : first.start()]
        context = flat[max(0, label.start() - 40) : first.start()]
        if (
            NEW_SENTENCE.search(between)
            or OTHER_EVENT.search(between)
            or OTHER_EVENT.search(label[0])
            or UNCHANGED.search(context)
        ):
            continue
        # A table row can print the original date and the new one side by side.
        second = DATE.match(flat, first.end() + len(re.match(r"[ ,;–-]*", flat[first.end() :])[0]))
        value = normalize_date(first, flat[label.start() : first.start()])
        if not value:
            continue
        if second and (moved := normalize_date(second, "")):
            earlier.append(value)
            new.append((moved, flat[label.start() : second.end()]))
        elif EARLIER.search(context) and not LATER.search(context):
            earlier.append(value)
        else:
            new.append((value, flat[label.start() : first.end()]))
    return [(value, evidence) for value, evidence in new if value], earlier


def deadline_changes(documents, deadlines=()):
    """Summarize extension and suspension notices for one tender.

    ``deadlines`` are the submission dates already extracted from the files.
    ``status`` is ``none``, ``extended``, ``suspended`` or ``review``.
    """
    changes, pauses, restarts, sources = [], [], [], set()
    for doc in documents:
        pages = doc["pages"]
        opening = " ".join(" ".join(p["text"] for p in pages).split())[:OPENING_CHARS]
        if not 0 < len(pages) <= MAX_NOTICE_PAGES or doc["path"].endswith(NOTICE_FILE):
            continue
        paused, restarted = SUSPENDED.search(opening), RESTARTED.search(opening)
        if not (paused or restarted or CHANGE.search(opening)):
            continue
        issued = _issued(pages)
        found, earlier = [], []
        if not restarted:
            for page in pages:
                new, old = _page_deadlines(page["text"])
                earlier.extend(old)
                found.extend((value, evidence, page) for value, evidence in new)
        # Repeated mentions agree on the day, but only some include the time.
        latest = max(found, key=lambda item: (item[0][:10], len(item[0])), default=None)
        if latest:
            value, evidence, page = latest
            sources.add(doc["path"])
            changes.append(
                dict(
                    value=value,
                    previous=max(earlier, default=None),
                    issued=issued,
                    source=doc["path"],
                    page=page["number"],
                    evidence=evidence,
                    review=page["method"].endswith("ocr"),
                    announced=bool(CHANGE.search(opening[:ANNOUNCEMENT_CHARS])),
                )
            )
        elif paused or restarted:
            match = restarted or paused
            entry = dict(issued=issued, source=doc["path"], page=pages[0]["number"], evidence=match[0])
            (restarts if restarted else pauses).append(entry)

    # The same notice is often saved twice, for example signed and unsigned.
    unique = {}
    for change in sorted(changes, key=lambda c: (c["value"][:10], c["review"], -len(c["value"]))):
        unique.setdefault(change["value"][:10], change)
    changes = list(unique.values())

    others = {d["value"] for d in deadlines if d["source"] not in sources}
    kept = []
    for change in changes:
        if not change["previous"]:
            before = [v for v in others if v[:10] < change["value"][:10]]
            if kept:
                change["previous"] = kept[-1]["value"]
            elif len({v[:10] for v in before}) == 1:
                change["previous"] = max(before, key=len)
        # A short call for tenders can mention extensions without announcing one.
        announced = change.pop("announced")
        if change["previous"] and change["previous"][:10] >= change["value"][:10]:
            continue
        if change["previous"] or announced:
            kept.append(change)
    current = kept[-1] if kept else None

    status = "extended" if current else "none"
    pause = max(pauses, key=lambda p: p["issued"] or "", default=None)
    if pause:
        resumed = [c["issued"] for c in kept if c["issued"]]
        if not current:
            status = "suspended"
        elif not pause["issued"] or not resumed:
            status = "review"
        elif pause["issued"] > max(resumed):
            status = "suspended"
    return dict(
        status=status,
        current=current["value"] if current else None,
        changes=kept,
        suspensions=pauses,
        restarts=restarts,
    )


def describe(summary):
    """Explain the result in one or two sentences for the terminal and checklist."""
    if summary["status"] == "none":
        return ""
    dates = [c["value"] for c in summary["changes"]]
    moved = ""
    if dates:
        first = summary["changes"][0]["previous"]
        path = " → ".join([first, *dates] if first else dates)
        moved = f"Deadline moved: {path}." if first else f"A later notice sets the deadline: {path}."
    if summary["status"] == "suspended":
        return f"{moved} The tender was suspended and no newer deadline was found.".strip()
    if summary["status"] == "review":
        return f"{moved} A suspension notice also exists. Check which came last."
    return f"{moved} Confirm the latest date with the buyer."
