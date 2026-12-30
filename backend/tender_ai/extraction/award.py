"""Find how the winner is chosen: the method, the points for quality and price, and the lowest score.

A table of points is only used when its two parts add up to 100, or to the total it names.
The points of each single criterion are left out, because their tables differ too much.
"""

import re

METHODS = {
    "Best quality and price": re.compile(
        r"miglior(?:e)?\s+rapporto\s+(?:tra\s+)?qualit[àa]\s*(?:/|e|-|–)?\s*prezzo", re.I
    ),
    "Lowest price": re.compile(r"\bminor(?:e)?\s+prezzo|massimo\s+ribasso", re.I),
}
AWARD = re.compile(r"aggiudic", re.I)
# "Procedures awarded at the lowest price" in the rules of a committee is about other tenders.
OTHER = re.compile(
    r"\bnel caso (?:di|in cui)|\bqualora|(?:nelle )?procedure (?:aggiudicate|con)|anomal", re.I
)
PART = re.compile(
    r"^\W*(?:[A-Z]\W\s*)?(?:(?:punteggio|offerta|valutazione|punti|max(?:imo)?)\s+)*"
    r"(tecnic[ao]|economic[ao])(?:\s*\([A-Z.]{1,5}\))?[\s:.…–=-]*(?:max(?:imo)?\.?\s*)?(?:punti\s*)?"
    r"(\d{1,3})(?:[.,]0+)?\s*(?:/\s*100|punti|pt\.?)?\W*$",
    re.I,
)
TOTAL = re.compile(r"^\W*totale\D{0,40}(\d{2,3})(?:[.,]0+)?\s*(?:punti)?\W*$", re.I)
IN_TEXT = re.compile(
    r"offerta\s+tecnica\W{1,4}(?:fino\s+a\s+)?(?:un\s+)?(?:max(?:imo)?\s+(?:di\s+)?)?(?:punti\s+)?(\d{2})(?:\s*punti|/100)?"
    r".{1,60}?offerta\s+economica\W{1,4}(?:fino\s+a\s+)?(?:un\s+)?(?:max(?:imo)?\s+(?:di\s+)?)?(?:punti\s+)?(\d{2})\b",
    re.I | re.S,
)
LOWEST = re.compile(
    r"soglia\s+(?:minima\s+)?(?:di\s+)?(?:sbarramento|qualitativa)?[^.;]{0,80}?(?:pari\s+a|di|almeno)\s+"
    r"(?:punti\s+)?(\d{1,2})(?:[.,]\d+)?(?:\s*/\s*\d+)?\s*(punti|per|su|\()?",
    re.I,
)


def _item(source, page, excerpt, title, detail, unclear=False):
    """Describe one finding with its page and words."""
    return dict(
        kind="award",
        title=title,
        detail=detail,
        unclear=unclear,
        source=str(source),
        page=page,
        excerpt=" ".join(excerpt.split())[:400],
    )


def _points(source, page, text):
    """Yield the tables of points on one page as (quality, price, words, line)."""
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        first = PART.match(line)
        if not first or not first[1].lower().startswith("tecnic"):
            continue
        for after in range(index + 1, min(index + 4, len(lines))):
            second = PART.match(lines[after])
            if not second or not second[1].lower().startswith("economic"):
                continue
            quality, price = int(first[2]), int(second[2])
            total = next((m for row in lines[after + 1 : after + 4] if (m := TOTAL.match(row))), None)
            if quality + price == (int(total[1]) if total else 100):
                shown = lines[index : after + 1] + ([total[0]] if total else [])
                yield quality, price, " ".join(shown), index
            break
    if match := IN_TEXT.search(text):
        if int(match[1]) + int(match[2]) == 100:
            yield int(match[1]), int(match[2]), match[0], -1


def find_award(pages):
    """List what the documents say about choosing the winner, each with its page and words."""
    methods, points, lowest = {}, {}, {}
    for source, page, text in pages:
        text = str(text)
        flat = " ".join(text.split())
        # A contents page names every heading but decides nothing.
        if len(re.findall(r"\.{6,}", text)) > 4:
            continue
        for title, pattern in METHODS.items():
            for match in pattern.finditer(flat):
                around = flat[max(0, match.start() - 260) : match.end() + 120]
                if not AWARD.search(around) or OTHER.search(
                    flat[max(0, match.start() - 160) : match.end() + 40]
                ):
                    continue
                start = max(0, match.start() - 160)
                methods.setdefault(title, (source, page, flat[start : match.end() + 120]))
        for quality, price, excerpt, _ in _points(source, page, text):
            points.setdefault((quality, price), (source, page, excerpt))
        for match in LOWEST.finditer(flat):
            if match[2] and re.search(
                r"sbarramento|tecnic|qualit", flat[match.start() : match.end() + 60], re.I
            ):
                excerpt = flat[max(0, match.start() - 60) : match.end() + 80]
                lowest.setdefault(int(match[1]), (source, page, excerpt))
    found = []
    for title, place in methods.items():
        found.append(_item(*place, "How the winner is chosen", title, unclear=len(methods) > 1))
    for (quality, price), place in points.items():
        detail = f"{quality} points for quality, {price} for price"
        found.append(_item(*place, "Points", detail, unclear=len(points) > 1))
    for score, place in lowest.items():
        found.append(_item(*place, "Lowest score for quality", f"{score} points", unclear=len(lowest) > 1))
    return found
