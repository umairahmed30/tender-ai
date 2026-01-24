"""Let a person check the draft labels one by one.

Answers are written into the label files that the benchmarks read. A checked label
gets an entry under ``checks``. A wrong one is also replaced, and its old value kept.
Nothing here uses the extractor, so its mistakes cannot leak into the answer key.
"""

import json
import re
import threading
from decimal import Decimal, InvalidOperation
from html import unescape
from pathlib import Path

from tender_ai.collector.file_choice import readable_name
from tender_ai.core.config import BACKEND_DIR
from tender_ai.database.notices import buyer_files, rome_now
from tender_ai.database.pages import read_pages
from tender_ai.documents.page_view import page_words

FOLDER = BACKEND_DIR / "benchmarks" / "labels"
# The sets that were never used to write rules come first: they matter most.
SETS = ("unseen", "new", "fresh", "heldout", "tune")
RESULTS = ("correct", "corrected", "unsure")
PLACES = 8
_LOCK = threading.Lock()
# Sections that usually hold the answer when its own words are missing.
SECTIONS = {
    "turnover": r"capacit. economic|requisiti special|requisiti di capacit",
    "similar_work": r"capacit. tecnic|requisiti special|requisiti di capacit",
    "penalty_cap": r"\bpenal[ei]\b",
    "cpv": r"oggetto dell.appalto",
}

NUMBER = r"\d+(?:\.\d{1,2})?"
PENALTY = rf"(?:€{NUMBER}|{NUMBER}(?:–{NUMBER})?[%‰])"
# For each field: the words to look for, and the form an answer must have.
FIELDS = {
    "turnover": (r"fatturat|volume d.affari", rf"{NUMBER}|x{NUMBER}|none|stated"),
    "similar_work": (
        r"analogh|servizi (?:svolti|identici|similari)|forniture (?:identiche|similari)",
        rf"{NUMBER}|x{NUMBER}|[1-9]\d? contracts|none|stated",
    ),
    "penalty_rate": (r"\bpenal[ei]|giorno di ritardo", rf"{PENALTY}|stated"),
    "penalty_cap": (r"penali.{0,200}\d+ ?%|\d+ ?%.{0,200}penali", rf"{NUMBER}%|stated"),
    "deadline": (r"termine.{0,80}offert|offert.{0,80}entro|scadenza", r"\d{4}-\d\d-\d\d(?: \d\d:\d\d)?"),
    "contract_value": (r"valore.{0,40}stimat|base d.(?:asta|appalto)|importo complessivo", NUMBER),
    "cpv": (r"\bcpv\b", r"\d{8}(?:-\d)?"),
    "duration": (r"\bdurata\b", r"\d+ (?:giorni|settimane|mesi|anni)"),
    "guarantee": (r"(?:garanzia|cauzione) provvisoria", rf"{NUMBER}%"),
}


def _file(name):
    if name not in SETS:
        raise LookupError("Unknown set of labels.")
    return FOLDER / f"{name}.json"


def load(name):
    return json.loads(_file(name).read_text(encoding="utf-8"))


def _write(name, cases):
    file = _file(name)
    new = file.with_suffix(".new")
    new.write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    new.replace(file)


def labels(case):
    """List (field, label) of one tender in the order they are asked."""
    found = {**case.get("requirements", {}), **case.get("expected", {})}
    return [(field, found[field]) for field in FIELDS if field in found]


def questions():
    """List every label as (set, tender ID, field, check or None)."""
    return [
        (name, case["tender_id"], field, case.get("checks", {}).get(field))
        for name in SETS
        if _file(name).is_file()
        for case in load(name)
        for field, _ in labels(case)
    ]


def overview():
    """Count for every set how many labels are checked and what the answers were."""
    listed, result = questions(), []
    for name in SETS:
        own = [question for question in listed if question[0] == name]
        if not own:
            continue
        counts = {kind: sum(bool(q[3]) and q[3]["result"] == kind for q in own) for kind in RESULTS}
        waiting = next((q for q in own if not q[3]), None)
        result.append(
            dict(
                name=name,
                tenders=len({q[1] for q in own}),
                total=len(own),
                **counts,
                next=dict(set=name, tender_id=waiting[1], field=waiting[2]) if waiting else None,
                unclear=[
                    dict(set=name, tender_id=case["tender_id"], field=field)
                    for case in load(name)
                    for field in case.get("unclear", {})
                    if field not in case.get("checks", {})
                ],
            )
        )
    return result


def number_in(text):
    """Read an Italian number such as 1.838.359,00 or 0,5. Returns None for other text."""
    text = text.strip("€%‰()[]«»\"“”'’;:").strip().rstrip(".,")
    if not re.fullmatch(r"\d{1,3}(?:[.’']\d{3})+(?:,\d{1,3})?|\d+(?:[.,]\d{1,3})?", text):
        return None
    if re.search(r"[.’']\d{3}(?:\D|$)", text):
        text = re.sub(r"[.’']", "", text)
    try:
        return Decimal(text.replace(",", ".")).normalize()
    except InvalidOperation:
        return None


def _numbers(field, label):
    """The numbers that prove a label, for finding them on the page."""
    if not label or field in ("deadline", "cpv"):
        return set()
    if any(form in label[0] for form in ("contracts", "x")) and "or" not in label[0]:
        return set()
    parts = [part for part in label[0].split(" or ") if not part.startswith("x")]
    return {Decimal(found).normalize() for part in parts for found in re.findall(r"\d+(?:\.\d+)?", part)}


def _has_value(field, label, text):
    """Say if the value of a label stands in a text, however it is written."""
    if not label:
        return False
    if field == "cpv":
        return label[0][:8] in text
    if field == "deadline":
        year, month, day = label[0][:10].split("-")
        return bool(
            re.search(rf"\b0?{int(day)}[./-]0?{int(month)}[./-]{year}|\b0?{int(day)}\s+\w+\s+{year}", text)
        )
    wanted = _numbers(field, label)
    return bool(wanted) and any(number_in(word) in wanted for word in text.split())


def _excerpt(field, label, text):
    """Show the text around the best match."""
    flat = " ".join(text.split())
    spots = [match.start() for match in re.finditer(FIELDS[field][0], flat, re.I)]
    if not spots and field in SECTIONS:
        spots = [match.start() for match in re.finditer(SECTIONS[field], flat, re.I)]
    if not spots:
        return flat[:260]
    best = max(spots, key=lambda spot: _has_value(field, label, flat[spot : spot + 400]))
    start = max(0, best - 90)
    return ("…" if start else "") + flat[start : start + 340] + ("…" if start + 340 < len(flat) else "")


def places(db, case, field, label):
    """Find the pages to look at, best first. Labels give a page, but often not the file."""
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (case["tender_id"],)).fetchone()
    saved = set(buyer_files(json.loads(row[0] or "[]"))) if row else set()
    given = case.get("files", {}).get(field) if label else None
    if not given and field in case.get("expected", {}):
        given = case.get("file")
    found = []
    for path, page, text in read_pages(db, case["tender_id"]):
        if path not in saved:
            continue
        flat = " ".join(text.split())
        words = len(re.findall(FIELDS[field][0], flat, re.I))
        section = len(re.findall(SECTIONS[field], flat, re.I)) if field in SECTIONS else 0
        value = _has_value(field, label, text)
        here = bool(label) and page == label[1] and (path == given if given else True)
        score = 50 * here + 3 * min(words, 5) + min(section, 3) + 12 * (value and (words > 0 or here))
        relevant = bool(words or section or (here and (value or given)))
        if relevant or here:
            found.append((score, path, page, text, relevant))
    if given and label and not any(path == given and page == label[1] for _, path, page, *_ in found):
        found.append((50, given, label[1], "", True))
    # Other files also have a page with this number. Show those only when nothing else fits it.
    if not label or any(item[4] and item[2] == label[1] for item in found):
        found = [item for item in found if item[4]]
    found.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [
        dict(
            name=Path(path).name,
            label=readable_name(path),
            page=page,
            # The page the draft names. The others are just places with the same words.
            named=bool(label) and page == label[1] and (path == given if given else index == 0),
            image=path.lower().endswith(".pdf"),
            excerpt=_excerpt(field, label, text),
            text=text[:6000],
        )
        for index, (_, path, page, text, _) in enumerate(found[:PLACES])
    ]


def label(name, tender_id, field):
    """Return one label as [value, page], or None when it says that nothing is mentioned."""
    for case in load(name):
        found = dict(labels(case))
        if case["tender_id"] == tender_id and field in found:
            return found[field]
    raise LookupError("This label does not exist.")


def question(db, name, tender_id, field):
    """Return one label with the places to look at and the questions before and after it."""
    case = next((case for case in load(name) if case["tender_id"] == tender_id), None)
    draft = label(name, tender_id, field)
    own = [q for q in questions() if q[0] == name]
    index = next(i for i, q in enumerate(own) if q[1:3] == (tender_id, field))

    def link(found):
        return dict(set=found[0], tender_id=found[1], field=found[2]) if found else None

    # After the last one, go back to those that were skipped.
    later = own[index + 1 :] + own[:index]
    return dict(
        set=name,
        tender_id=tender_id,
        title=unescape(case.get("title") or ""),
        buyer=unescape(case.get("buyer") or ""),
        field=field,
        value=draft[0] if draft else None,
        page=draft[1] if draft else None,
        quote=case.get("quotes", {}).get(field),
        quote_en=case.get("quotes_en", {}).get(field),
        unclear=case.get("unclear", {}).get(field),
        notes=case.get("notes"),
        check=case.get("checks", {}).get(field),
        number=index + 1,
        total=len(own),
        checked=sum(bool(q[3]) for q in own),
        places=places(db, case, field, draft),
        previous=link(own[index - 1] if index else None),
        next=link(next((q for q in later if not q[3]), None)),
    )


def answer(name, tender_id, field, result, value=None, page=None):
    """Save what a person found. ``value`` None with "corrected" means the document says nothing."""
    if result not in RESULTS:
        raise ValueError("Unknown answer.")
    with _LOCK:
        cases = load(name)
        case = next((case for case in cases if case["tender_id"] == tender_id), None)
        group = next(
            (case[key] for key in ("requirements", "expected") if case and field in case.get(key, {})), None
        )
        if group is None:
            raise LookupError("This label does not exist.")
        old = case.get("checks", {}).get(field, {})
        # Answering again starts from the draft, not from an earlier correction.
        draft = old["draft"] if "draft" in old else group[field]
        check = dict(result=result, at=rome_now()[:10])
        group[field] = draft
        if result == "corrected":
            label = None
            if value is not None:
                parts = [part.strip() for part in value.split(" or ")]
                if not all(re.fullmatch(FIELDS[field][1], part) for part in parts):
                    raise ValueError("This value does not have the expected form.")
                if type(page) is not int or not 1 <= page <= 5000:
                    raise ValueError("Enter the page number where it is written.")
                label = [" or ".join(parts), page]
            if label == draft:
                raise ValueError("This is the same as the draft. Choose “Correct” instead.")
            group[field] = label
            check["draft"] = draft
        case.setdefault("checks", {})[field] = check
        done = all(key in case["checks"] for key, _ in labels(case))
        case["status"] = "checked" if done else "draft"
        _write(name, cases)


def scored(case, field):
    """A label that a person could not decide is left out of the scores."""
    return case.get("checks", {}).get(field, {}).get("result") != "unsure"


def progress(cases):
    """Say how much of a label file a person has checked."""
    total = sum(len(labels(case)) for case in cases)
    checks = [check["result"] for case in cases for check in case.get("checks", {}).values()]
    if not checks:
        return "These labels are drafts. A person has not checked them yet."
    text = f"Labels checked by a person: {len(checks)} of {total}"
    if checks.count("corrected"):
        text += f", {checks.count('corrected')} corrected"
    if checks.count("unsure"):
        text += f", {checks.count('unsure')} undecided and not scored"
    return text + "."


def marks(path, page, field, label):
    """Mark the value and the words of a field on a PDF page. A scan has no words to mark."""
    words = page_words(path, page)
    wanted, found = _numbers(field, label), []
    flat, starts = "", []
    for word, _ in words:
        starts.append(len(flat))
        flat += word + " "
    hits = (
        [match.span() for match in re.finditer(FIELDS[field][0].split(".{")[0], flat, re.I)] if words else []
    )
    for (word, box), start in zip(words, starts, strict=True):
        value = number_in(word) in wanted if wanted else False
        if field == "cpv" and label:
            value = label[0][:8] in word
        if field == "deadline" and label:
            value = _has_value(field, label, word)
        if value or any(start < end and first < start + len(word) for first, end in hits):
            found.append(dict(box=[round(edge, 4) for edge in box], value=value))
    return found
