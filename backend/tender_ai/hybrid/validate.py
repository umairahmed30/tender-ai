"""Check in code that the cited page proves an answer. The model is never trusted by itself."""

import re
from decimal import Decimal

from tender_ai.extraction.deadlines import DATE, normalize_date
from tender_ai.hybrid.schema import NONE, STATED, to_label

_SAME = str.maketrans(
    {"’": "'", "‘": "'", "`": "'", "´": "'", "“": '"', "”": '"', "«": '"', "»": '"', "–": "-", "—": "-"}
)
_NUMBER = re.compile(
    r"\d{1,3}(?:[.’' ]\d{3})+(?:,\d{1,3})?(?!\d)|\d{1,3}(?:,\d{3})+\.\d{2}(?!\d)|\d+(?:[.,]\d{1,3})?"
)
_WORDS = {
    "un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
    "otto": 8, "nove": 9, "dieci": 10, "venti": 20, "doppio": 2, "triplo": 3, "metà": Decimal("0.5"),
}  # fmt: skip
_NOT_REQUIRED = re.compile(
    r"\bnon\b.{0,60}(?:richiest|previst|prevede|applicabil|necessari|dovut)|\bnessun\w*\b.{0,60}requisit",
    re.I,
)
# A rule without a figure must at least name its subject.
_SUBJECT = {
    "turnover": r"fatturat|volume d.affari|ricavi|bilanci",
    "similar_work": r"analog|simil|affin|identic|di punta|serviz|fornitur|lavori",
    "penalty_rate": r"penal|ritard",
    "penalty_cap": r"penal",
}
_EQUAL = r"\bpari (?:almeno )?(?:al|allo|alla|ai|agli|all.|del)|non inferiore (?:al|allo|alla|ai|agli|all.)|uguale|corrispondente|1 volta|una volta|100 ?%"


# Bullets of symbol fonts are saved as characters that nobody can copy.
_BULLETS = re.compile("[\ue000-\uf8ff\u2022\u25aa\u25cf\u25a0\u25e6]")


def clean(text):
    """Join lines and drop invisible characters and bullets. Every word stays as it is."""
    text = _BULLETS.sub(" ", str(text).replace("\u00ad", ""))
    return re.sub(r"\s+", " ", text).strip()


def tidy(text):
    """Also ignore the style of quotation marks and dashes. Nothing else."""
    return clean(text).translate(_SAME)


def find_quote(quote, text):
    """Return the page's own wording of a quote, or None when the page does not contain it."""
    wanted, flat = tidy(quote), clean(text)
    # tidy() replaces single characters only, so positions are equal in both texts.
    start = flat.translate(_SAME).find(wanted) if wanted else -1
    return flat[start : start + len(wanted)] if start >= 0 else None


def numbers(text):
    """Read Italian numbers in a text, also when they are written as words."""
    found = set()
    for match in _NUMBER.finditer(text):
        word = match[0]
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{2}", word):
            word = word.replace(",", "")
        elif re.search(r"[.’' ]\d{3}(?!\d)", word):
            word = re.sub(r"[.’' ]", "", word)
        found.add(Decimal(word.replace(",", ".")).normalize())
    found |= {Decimal(value) for name, value in _WORDS.items() if re.search(rf"\b{name}\b", text, re.I)}
    return found


def _dates(text):
    """Return every date of a text, with the time when one is written near it."""
    flat, result = " ".join(text.split()), set()
    times = {
        f"{int(h):02}:{m}" for h, m in re.findall(r"\b([01]?\d|2[0-3]) ?[:.,] ?([0-5]\d)\b(?! ?[./]\d)", flat)
    }
    times |= {f"{int(h):02}:00" for h in re.findall(r"\bore ([01]?\d|2[0-3])\b(?! ?[:.,] ?\d)", flat, re.I)}
    for match in DATE.finditer(flat):
        value = normalize_date(match, flat[: match.start()])
        if value:
            result.add(value[:10])
            result |= {f"{value[:10]} {time}" for time in times}
    return result


def _unit_follows(value, unit, text):
    """The number must carry its unit, so that "10 giorni" cannot prove 10%."""
    sign = r"(?:%(?!o)|per ?cento)" if unit == "percent" else r"(?:‰|%o|°/°°|per ?mille|/ ?1000)"
    for match in _NUMBER.finditer(text):
        if value in numbers(match[0]) and re.match(rf"[^\d.;]{{0,45}}{sign}", text[match.end() :], re.I):
            return True
    words = [name for name, number in _WORDS.items() if Decimal(number) == value]
    return any(re.search(rf"\b{name}\b[^\d.;]{{0,20}}{sign}", text, re.I) for name in words)


def proves(item, quote):
    """Return why a quote does not contain the value of an answer, or None when it does."""
    field, unit, label = item["requirement_type"], item["unit"], to_label(item)
    if label == NONE:
        return None if _NOT_REQUIRED.search(quote) else "The quote does not say that nothing is required."
    if label == STATED:
        return None if re.search(_SUBJECT[field], quote, re.I) else "The quote does not mention this subject."
    if unit == "datetime":
        return None if label in _dates(quote) else "The date and time are not in the quote."
    if unit == "cpv":
        return (
            None
            if label in re.sub(r"(?<=\d) ?- ?(?=\d)", "-", tidy(quote))
            else "The code is not in the quote."
        )
    values = [Decimal(part) for part in re.findall(r"\d+(?:\.\d+)?", label)]
    if unit in ("percent", "per_mille"):
        # In "tra lo 0,5 e l'1 per mille" the unit is written once, after the last number.
        good = all(value.normalize() in numbers(quote) for value in values)
        good = good and any(_unit_follows(value.normalize(), unit, quote) for value in values)
        return None if good else "The rate is not in the quote."
    inside = numbers(quote)
    if unit == "times":
        value = values[0]
        good = value.normalize() in inside or any(
            (value * 100).normalize() == number and re.search(r"%|per ?cento", quote, re.I)
            for number in inside
        )
        if value == 1:
            good = bool(re.search(_EQUAL, quote, re.I))
        return None if good else "The multiple is not in the quote."
    return None if values[0].normalize() in inside else "The value is not in the quote."


def check(item, sent):
    """Check one answer against the pages that were sent.

    Returns (accepted answer, []) or (None, reasons). An accepted answer has the file,
    the page's own wording and the value in the label format.
    """
    try:
        label = to_label(item)
    except ValueError as exc:
        return None, [str(exc)]
    quote = item["exact_quote"]
    pages = [page for page in sent if page["page"] == item["page"]]
    if not pages:
        return None, ["This page was not sent."]
    # A bare figure proves a code or a total in a table, but not what a rule asks for.
    words = [word for word in re.findall(r"[^\W\d_]{2,}", quote) if word.lower() not in ("eur", "euro")]
    if not words and item["requirement_type"] in _SUBJECT:
        return None, ["The quote is too short to prove anything."]
    for page in pages:
        # Compare with the saved page and not with the shortened text that was sent.
        if found := find_quote(quote, page["text"]):
            if problem := proves(item, found):
                return None, [problem]
            return dict(
                field=item["requirement_type"],
                value=label,
                unit=item["unit"],
                quote=found,
                source=page["source"],
                page=page["page"],
            ), []
    elsewhere = [page["page"] for page in sent if find_quote(quote, page["text"])]
    note = f" It stands on page {elsewhere[0]}." if elsewhere else ""
    return None, ["The quote is not on the cited page." + note]
