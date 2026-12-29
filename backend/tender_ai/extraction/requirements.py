"""Find who may bid and what delays cost, with the page that states each rule.

Italian buyers reuse standard wording, so narrow patterns work well. A clause is
only reported with a value printed in the document. Anything else is left out,
because a wrong minimum could make a company skip a tender or be excluded.
"""

import hashlib
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from tender_ai.database.notices import is_summary

NUMBER = r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?"
MONEY = re.compile(rf"(?:€\.?|\beuro\b|\bEUR\b)\s*({NUMBER})|({NUMBER})\s*(?:€|\beuro\b|\bEUR\b)", re.I)
WORDS = {"un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "dieci": 10}
COUNT = r"(\d{1,2}|un[oa]?|due|tre|quattro|cinque)"
# A share or multiple of the contract value, for example "il doppio del valore stimato".
SHARE = re.compile(
    r"(?:(?P<double>doppio)|(?P<half>met[àa])|(?P<times>\d+(?:,\d+)?)\s*(?:\([^)]{0,20}\)\s*)?volt[ae]|"
    r"(?P<percent>\d+(?:,\d+)?)\s*(?:%|per cento)(?:\s*\([^)]{0,30}\))?)?\s*"
    r"(?:(?:de|a)l(?:l[ao’'])?|il|l[’'])?\s*"
    r"(?P<base>(?:valore|importo)\s+(?:\w+\s+){0,2}?"
    r"(?:stimato|a base|post[oa] a base|del(?:l[’'])? ?(?:lotto|appalto|affidamento)|massimo|dell[ae]\s+medesim)|base d[’']asta|"
    r"investimento\s+previsto|quello\s+(?:posto\s+)?(?:a\s+base|di\s+gara|del\s+lotto))",
    re.I,
)
LIMIT = re.compile(
    r"non\s+inferior[ei]|almeno|superior[ei]|\bpari\b|minim[oa]|importo\s+complessivo|\bdi\s+importo\b", re.I
)
# A requirement ends where its proof, the next numbered item or a new sentence begins.
# "a. Per il Lotto 1" is an item of a list, not a new sentence.
STOP = re.compile(
    r"(?<!\s[a-z])\.-?\s+(?=[A-ZÀ-Ü])|;\s|\bLa comprova\b|\bTale requisito\b|REQUISIT[OI]\s+DI\b|\s[b-h]\)\s|\bNota:",
    re.S,
)
BLANK = re.compile(r"_{3,}|…{2,}|\.{5,}")
PERIOD = re.compile(
    r"migliori\s+(?P<best>tre|due|\d)\s+(?:\w+,?\s+){0,5}?degli\s+ultimi\s+(?P<of>cinque|tre|dieci|\d+)|"
    r"ultim[io]\s+(?P<last>\d+|due|tre|cinque|dieci)\b|(?P<three>triennio|^fatturato\s+(?:\w+\s+)?triennale)|(?P<ten>decennio)|"
    r"(?P<before>\d+|tre|cinque|dieci)\s+anni\s+(?:antecedent|precedent)",
    re.I,
)
TURNOVER = re.compile(
    r"fatturato\s+(?:\w+\s+){0,2}?(?:globale|minimo|specifico|medio|annuo|complessivo)\b|raccolta\s+premi\b",
    re.I,
)
# These sentences explain how to prove or share the requirement, not how high it is.
ABOUT = re.compile(
    r"requisito\s+(?:relativo|del|di|dei|delle)\b[^.;:]{0,40}$|misura\s+\(importo\)[^.;]{0,60}$|quale\s+$",
    re.I,
)
WORK = re.compile(
    r"\baver[e]?\s+(?:\w+\s+){0,4}?(?:eseguito|svolto|effettuato|espletato|prestato|stipulato)\b|"
    r"\besecuzione\s*(?:regolare\s*)?,?\s*(?:negli|nell[’']|nel|di\s+(?:almeno|servizi|forniture))|"
    r"\bdimostrazione\s+della\s+(?:fornitura|esecuzione)|\b(?:realizzato|erogato)\s+(?:regolarmente|negli)\b",
    re.I,
)
# Common for architects and engineers. These words also introduce proof and forms,
# so they only count together with a minimum.
WORK_LIST = re.compile(
    r"\belenco\s+(?:d(?:i|ei|el)\s+)?(?:principali\s+)?(?:servizi|forniture|lavori)\b[^.;:]{0,110}?"
    r"\b(?:espletat|esegui|svolt|prestat|effettuat)\w*|"
    r"\bha\s+(?:regolarmente\s+)?(?:espletato|eseguito|svolto|effettuato)\b|"
    r"\bsvolgimento\s+(?:negli|nell[’']|nei|nel)\b",
    re.I,
)
WORK_KIND = re.compile(r"serviz|fornitur|contratt|lavor|prestazion|analog", re.I)
CONTRACTS = re.compile(
    rf"almeno\s+(?:almeno\s+)?(?:n[.°]?\s*)?{COUNT}\s*(?:\(\w+\)\s*)?(?:contratt|serviz|fornitur|sistem)",
    re.I,
)
INSURANCE = re.compile(r"(?:copertura|polizza)\s+assicurativa\s+contro\s+i\s+rischi\s+professionali", re.I)
REGISTERS = {
    "Business register (Camera di Commercio)": r"iscri\w+\s+(?:\w+\s+){0,2}?(?:registro\s+delle\s+imprese|"
    r"camera\s+di\s+commercio|c\.?c\.?i\.?a\.?a)",
    "Waste operators register (Albo Gestori Ambientali)": r"albo\s+(?:nazionale\s+)?(?:de[il]\s+)?gestori\s+ambientali",
    "Employment agencies register (Ministry of Labour)": r"albo\s+(?:\w+\s+){0,4}?agenzie\s+(?:per\s+il|di)\s+(?:lavoro|"
    r"somministrazione)|albo\s+istituito\s+presso\s+il\s+ministero\s+del\s+lavoro",
    "Insurance authorisation (IVASS)": r"(?:autorizza|iscri)\w+[^.;]{0,120}\bIVASS\b",
}
REGISTERS = {name: re.compile(pattern, re.I) for name, pattern in REGISTERS.items()}
NOT_REQUIRED = re.compile(
    r"requisiti\s+di\s+capacit[àa]['’]?\s+(economic|tecnic)\w*[\s/-]+(?:e\s+)?\w+\W{0,3}"
    r"(?:non\s+(?:sono\s+)?(?:richiest|previst)|la\s+presente\s+procedura(?:\s+di\s+gara)?\s+non\s+prevede)|"
    r"non\s+sono\s+(?:richiesti|previsti)\s+requisiti(?:\s+speciali)?\s+di\s+capacit[àa]\s+(economic|tecnic)",
    re.I,
)
SELECTION = re.compile(
    r"idoneit[àa]['’]?\s+professionale|requisiti\s+generali|requisiti\s+di\s+capacit", re.I
)
RELIANCE = re.compile(r"avvali|avval-|ausiliari", re.I)
REQUIREMENT_PAGE = re.compile(r"idoneit[àa]['’]?\s+professionale|requisit[oi]\s+(?:di|speciali)", re.I)
SOA = re.compile(
    r"\b(O[GS]\s?\d{1,2}(?:-?[AB])?)\b[^.;]{0,60}?\bclass(?:ifica|e|\.)?\s*(VIII|VII|VI|IV|V|I{1,3})(?:[\s-]?(bis))?\b",
    re.I,
)
CERTIFICATE = re.compile(
    r"\b(?:UNI\s+)?(?:CEI\s+)?(?:EN\s+)?(ISO)(?:/IEC)?\s*(\d{4,5})|\b(SA)\s?(8000)\b|\b(UNI/PdR)\s*(125)\b"
)
MANAGEMENT = {
    "9001",
    "14001",
    "45001",
    "27001",
    "27017",
    "27018",
    "13485",
    "37001",
    "20000",
    "22301",
    "22000",
}
MANAGEMENT |= {"50001", "8000", "125"}
DISCOUNT = re.compile(
    r"riduzion|ridott|\b[235]0\s*%\s+per\s+il\s+possesso|garanzia\s+provvisoria|\bcauzion", re.I
)
POINTS = re.compile(
    r"\d\s+punt[io]\b|\bpunt[io]\s*:?\s*\d|punteggi|\bcriteri[o]?\b|premial|premiant|\bpt\.|tabellar|"
    r"\bS[ÌI]\s*[:=]|\bmax\b",
    re.I,
)
HOLD = re.compile(r"possess|certificazion|valutazion[ei]\s+di\s+conformit", re.I)
MUST = re.compile(r"pena\s+di\s+esclusione|requisit|dev[eo](?:no)?\s+|obbligator|possesso", re.I)

PENALTY = re.compile(r"\bpenal(?:e|i|it[àa])\b(?!\s+(?:per\s+(?:delitti|i\s+reati)|previste\s+dall))", re.I)
# Rates are small, so both "0,5" and "0.5" are decimals here.
RATE_NUMBER = r"(?<![\d.,])\d+(?:[.,]\d+)?"
PER_MILLE = rf"({RATE_NUMBER}|\buno)\s*(?:\([^)]{{0,40}}\)\s*)?(?:‰|per\s*mille)"
RANGE = re.compile(
    rf"(?:\btra|\bminimo)\s[^\d;]{{0,30}}?({RATE_NUMBER})\s*"
    r"(?:\([^)]{0,40}\)\s*)?(?:(?:‰|per\s*mille)\s*)?"
    rf"[^\d;]{{0,45}}?\b(?:e|ed|a|massimo)\b[^\d;]{{0,30}}?{PER_MILLE}",
    re.I,
)
RATE = re.compile(PER_MILLE, re.I)
SHARE_RATE = re.compile(
    rf"penal\w+\s+(?:\w+\s+){{0,4}}?(?:pari\s+(?:al(?:lo|l[’'])?)|del(?:lo|l[’'])?)\s*({RATE_NUMBER})\s*%",
    re.I,
)
AMOUNT_RATE = re.compile(r"penal\w+,?\s+(?:\w+,?\s+){0,9}?(?:€\.?|euro)\s*(" + NUMBER + ")", re.I)
AMOUNT_RATE_AFTER = re.compile(
    r"penal\w+\s+(?:\w+\s+){0,3}?pari\s+ad?\s+(" + NUMBER + r")\s*(?:€|euro)", re.I
)
UNIT = re.compile(
    r"(?:per\s+(?:ogni|ciascun[ao]?)|giornalier|al\s+giorno)\s*(?:singol[ao]\s+)?(giorn|or[ae]\b|event|inadempi|violazion|episod|infrazion|\d+\s+minuti)?",
    re.I,
)
CAP = re.compile(
    r"penal(?:e|i|it[àa])\b[^;]{0,330}?(?:superar|superior|superi\b|supera\b|ecced|massim|limite|ammontare\s+uguale)"
    r"[^;]{0,90}?\b(\d{1,2}|dieci)\s*(?:\([^)]{0,25}\)\s*)?(?:%|per\s*cento)",
    re.I,
)
# "limite massimo previsto per le penali pari al 20%" names the limit first.
LIMIT_FIRST = re.compile(
    r"\b(?:limite|massim[oa])\s+(?:[\w-]+\s+){0,6}?(?:delle|le|di)\s+(?:\w+\s+)?penal(?:i|it[àa])\s[^.,;%‰]{0,40}?"
    r"\b(\d{1,2}|dieci)\s*(?:\([^)]{0,25}\)\s*)?(?:%|per\s*cento)",
    re.I,
)
NOT_CAP = re.compile(
    r"svincol|garantit|superior[ei]\s+a[il]?\s+\d+\s+giorn|\bminimo\b|per\s+ogni\s+evento", re.I
)
# "applicare le seguenti penali:" introduces a list or table of amounts.
LIST = re.compile(
    r"penal(?:i|it[àa])\b[^.;:]{0,30}\bseguito\b[^.;:]{0,40}:|seguenti\s+penal(?:i|it[àa])\b[^.;:]{0,40}:",
    re.I,
)
PACT_TITLE = re.compile(
    r"(?:patto|protocollo)\s+(?:d[’']\s*|di\s+)(?:integrit|legalit)|protocollo\s+d[’']\s*intesa", re.I
)
# Integrity pacts, police checks and gender reports carry fines unrelated to delays.
PACT = re.compile(
    r"interdittiv|antimafia|movimentazion\w+\s+finanziari|corruzion|interforze|patto\s+di\s+integrit|protocollo\s+di\s+legalit|L\.\s*68/|"
    r"tracciabilit|relazione\s+di\s+genere|parit[àa]\s+di\s+genere|quote\s+assunzional|non\s+sia\s+determinato|Allegato\s+II\.3\b",
    re.I,
)


def number(text):
    """Convert an Italian number such as 1.234,50 to a Decimal."""
    try:
        return Decimal(text.replace(".", "").replace(",", "."))
    except InvalidOperation:
        return None


def rate_value(text):
    """Convert 0,5 or 0.5 or uno to a Decimal."""
    return Decimal(1) if text.lower() == "uno" else Decimal(text.replace(",", "."))


def money(match):
    return number(match[1] or match[2])


def plain(value):
    """Write a Decimal without trailing zeros or an exponent."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def period(text):
    """Describe the years that count towards a requirement."""
    match = PERIOD.search(text)
    if not match:
        return ""

    def count(name):
        return WORDS.get(match[name].lower(), match[name])

    if match["best"]:
        return f"best {count('best')} of the last {count('of')} years"
    if match["three"] or match["ten"]:
        return "last 3 years" if match["three"] else "last 10 years"
    return f"last {count('last' if match['last'] else 'before')} years"


def threshold(text):
    """Return (amounts, share of the contract value) stated after a limiting word."""
    limit = LIMIT.search(text)
    if not limit:
        return [], None
    rest = text[limit.start() :]
    amounts = [value for m in MONEY.finditer(rest) if (value := money(m)) and value >= 1000]
    if amounts:
        # Several figures are normal only when each lot has its own minimum.
        return (list(dict.fromkeys(amounts)) if re.search(r"\blott", rest, re.I) else amounts[:1]), None
    share = SHARE.search(rest)
    if not share:
        return [], None
    if share["double"]:
        factor = Decimal(2)
    elif share["half"]:
        factor = Decimal("0.5")
    elif share["times"]:
        factor = number(share["times"])
    elif share["percent"]:
        factor = number(share["percent"]) / 100
    else:
        factor = Decimal(1)
    return [], factor


def _sentence(text, start, size=520):
    """Return the requirement that begins at start."""
    part = text[start : start + size]
    if re.search(r"\blott[oi]\b", part, re.I):
        part = text[start : start + 900]
    for stop in STOP.finditer(part, 12):
        # A list of minimums, one for each lot, is a single requirement.
        if stop[0].startswith(";") and re.search(r"\blott[oi]\b", part[: stop.end() + 160], re.I):
            continue
        # "In particolare" gives the amount for the sentence before it.
        if part[stop.end() :].startswith("In particolare"):
            continue
        return part[: stop.start()]
    return part


def _minimum(kind, title, text, start, clause, extra=()):
    amounts, share = threshold(clause)
    if BLANK.search(clause) and not amounts:
        return None
    if not amounts and share is None:
        return None
    return dict(
        kind=kind,
        title=title,
        amounts=[plain(value) for value in amounts],
        share=plain(share) if share is not None else None,
        period=period(clause),
        notes=list(extra),
        start=start,
        end=start + len(clause),
    )


def _average(words):
    """A yearly average is a much higher bar than the same amount in total."""
    return ["average per year"] if re.search(r"\bmedio\b", words, re.I) else []


def _eligibility(text, page_text):
    for match in TURNOVER.finditer(text):
        if ABOUT.search(text[max(0, match.start() - 90) : match.start()]):
            continue
        clause = _sentence(text, match.start())
        title = (
            "Minimum turnover" if match[0].lower().startswith("fatturato") else "Minimum insurance premiums"
        )
        if re.search(r"importi\s+indicati\s+in\s+tabella", clause, re.I):
            # The amounts follow in a table with one row for each lot.
            clause = text[match.start() : match.start() + 1000]
            amounts = [plain(v) for m in MONEY.finditer(clause) if (v := money(m)) and v >= 1000]
            if amounts:
                yield dict(
                    kind="turnover",
                    title=title,
                    amounts=list(dict.fromkeys(amounts)),
                    share=None,
                    period=period(clause),
                    notes=[],
                    start=match.start(),
                    end=match.start() + len(clause),
                )
        elif item := _minimum("turnover", title, text, match.start(), clause, _average(match[0])):
            yield item
    for match in WORK.finditer(text):
        clause = _sentence(text, match.start())
        similar = re.search(r"analogh|analog[oa]\b", clause, re.I)
        if re.search(r"fatturato", clause[:80], re.I) or not WORK_KIND.search(clause):
            continue
        if not period(clause) and not similar:
            continue
        count = CONTRACTS.search(clause)
        notes = [f"at least {WORDS.get(count[1].lower(), count[1])} contract(s)"] if count else []
        item = _minimum("similar_work", "Similar past contracts", text, match.start(), clause, notes)
        if not item and period(clause) and (count or similar) and not BLANK.search(clause):
            item = dict(
                kind="similar_work",
                title="Similar past contracts",
                amounts=[],
                share=None,
                period=period(clause),
                notes=notes or ["no minimum amount stated here"],
                start=match.start(),
                end=match.start() + len(clause),
            )
        if item:
            yield item
    for match in WORK_LIST.finditer(text):
        clause = _sentence(text, match.start(), 640)
        if period(clause) and WORK_KIND.search(clause) and not re.search(r"fatturato", clause[:80], re.I):
            if item := _minimum("similar_work", "Similar past contracts", text, match.start(), clause):
                yield item
    for match in INSURANCE.finditer(text):
        if ABOUT.search(text[max(0, match.start() - 90) : match.start()]):
            continue
        clause = _sentence(text, match.start(), 320)
        if item := _minimum("insurance", "Professional insurance", text, match.start(), clause):
            yield item
    for match in NOT_REQUIRED.finditer(text):
        financial = (match[1] or match[2]).lower() == "economic"
        yield dict(
            kind="turnover" if financial else "similar_work",
            title="No financial minimum required" if financial else "No past experience required",
            none=True,
            start=match.start(),
            end=match.end() + 90,
        )
    if REQUIREMENT_PAGE.search(page_text):
        for title, pattern in REGISTERS.items():
            for match in pattern.finditer(text):
                near = text[max(0, match.start() - 160) : match.end() + 160]
                waived = re.match(r"[^.;]{0,60}\bnon\s+è\s+richiest", text[match.end() :], re.I)
                if waived or BLANK.search(near) or RELIANCE.search(near):
                    continue
                if title.startswith("Business") and not SELECTION.search(
                    text[max(0, match.start() - 900) : match.start()]
                ):
                    continue
                yield dict(kind="registration", title=title, start=match.start(), end=match.end() + 120)
                break
    for match in SOA.finditer(text):
        level = match[2].upper() + (" bis" if match[3] else "")
        name = re.sub(r"\s", "", match[1]).upper()
        yield dict(
            kind="soa",
            title=f"SOA {name}, class {level}",
            start=max(0, match.start() - 60),
            end=match.end() + 40,
        )
    for match in CERTIFICATE.finditer(text):
        body, code = (part for part in match.groups() if part)
        # Product and drawing standards are not certificates that a bidder holds.
        if code not in MANAGEMENT:
            continue
        name = f"{body} {code}"
        before = text[max(0, match.start() - 420) : match.start()]
        after = text[match.end() : match.end() + 160]
        if DISCOUNT.search(before + after) or not HOLD.search(before[-160:]):
            continue
        if POINTS.search(before + after):
            use = "points"
        elif SELECTION.search(page_text) and MUST.search(before[-220:] + after):
            use = "required"
        else:
            continue
        start = max(0, match.start() - 160)
        yield dict(kind="certificate", title=name, use=use, start=start, end=match.end() + 80)


def _unit(text):
    match = UNIT.search(text)
    if not match:
        return ""
    word = (match[1] or "").lower()
    if word.startswith("giorn") or "giorn" in match[0].lower():
        return "day"
    if word[:1].isdigit():
        return word.split()[0] + " minutes"
    return "hour" if word.startswith("or") else "breach" if word else ""


def _same_sentence(before, after):
    """Drop neighbouring clauses, so a unit is never borrowed from another penalty."""
    ends = r";|:\s*(?=[-•])|\.\s+(?=[A-ZÀ-Ü])|\s\d\.\s"
    return re.split(ends, before)[-1], re.split(ends, after)[0]


def _penalties(text):
    taken = []

    def rate(match, value):
        near = text[max(0, match.start() - 330) : match.end() + 220]
        if PACT.search(text[max(0, match.start() - 700) : match.end() + 120]) or not PENALTY.search(near):
            return None
        if any(a < match.end() and match.start() < b for a, b in taken):
            return None
        taken.append((match.start(), match.end()))
        before, after = _same_sentence(
            text[max(0, match.start() - 260) : match.start()], text[match.end() : match.end() + 160]
        )
        unit = _unit(after) or _unit(match[0]) or _unit(before)
        return dict(
            kind="penalty_rate",
            title="Penalty",
            value=value,
            unit=unit,
            start=max(0, match.start() - 180),
            end=match.end() + 160,
        )

    for match in CAP.finditer(text):
        value = 10 if match[1].lower() == "dieci" else int(match[1])
        # Judge only the last sentence about penalties, not the ones before it.
        start = match[0].lower().rfind("penal")
        clause = match[0][start:]
        # "Il limite massimo delle penali è pari al 10%" puts the limit first.
        limited = CAP.search(clause) or re.search(r"\bmassim\w+\s+(?:\w+\s+){0,2}$", match[0][:start], re.I)
        if value > 20 or not limited or PACT.search(clause) or NOT_CAP.search(clause):
            continue
        taken.append((match.start(1), match.end()))
        yield dict(
            kind="penalty_cap",
            title="Penalty limit",
            value=f"{value}%",
            start=match.start(),
            end=match.end() + 90,
        )
    for match in LIMIT_FIRST.finditer(text):
        value = 10 if match[1].lower() == "dieci" else int(match[1])
        around = text[max(0, match.start() - 60) : match.end()]
        if value > 20 or PACT.search(around) or NOT_CAP.search(match[0]):
            continue
        if any(a <= match.start(1) < b for a, b in taken):
            continue
        taken.append((match.start(1), match.end()))
        yield dict(
            kind="penalty_cap",
            title="Penalty limit",
            value=f"{value}%",
            start=match.start(),
            end=match.end() + 90,
        )
    for match in RANGE.finditer(text):
        low, high = (rate_value(v) for v in match.groups())
        if item := rate(match, f"{plain(low)}–{plain(high)}‰"):
            yield item
    for match in RATE.finditer(text):
        value = rate_value(match[1])
        if value and value <= 30 and (item := rate(match, f"{plain(value)}‰")):
            yield item
    for match in SHARE_RATE.finditer(text):
        if re.search(r"maggiorat|complessiv|massim", match[0], re.I):
            continue
        if item := rate(match, f"{plain(rate_value(match[1]))}%"):
            yield item
    for pattern in (AMOUNT_RATE, AMOUNT_RATE_AFTER):
        for match in pattern.finditer(text):
            if item := rate(match, f"€{plain(number(match[1]))}"):
                yield item
    for heading in LIST.finditer(text):
        for match in list(MONEY.finditer(text, heading.end(), heading.end() + 700))[:6]:
            if (value := money(match)) and value >= 10 and (item := rate(match, f"€{plain(value)}")):
                yield item


def _is_pact(opening):
    """Recognise an integrity pact by its title, not by a mention in a table of contents."""
    title = PACT_TITLE.search(opening)
    return bool(title) and not re.search(r"\b(?:indice|sommario)\b", opening[: title.start()], re.I)


def find_requirements(pages):
    """Return eligibility and penalty clauses from (path, page, text) rows.

    Equal values are reported once, at the first page that states them.
    """
    rows = [(str(path), page, " ".join(str(text).split())) for path, page, text in pages]
    # Penalties in an integrity pact are not about the contract work.
    pacts = {path for path, page, text in rows if page == 1 and _is_pact(text[:1500])}
    found, seen = [], set()
    for index, (path, page, text) in enumerate(rows):
        if is_summary(path):
            continue
        joined = text
        # Clauses often continue on the next page.
        if index + 1 < len(rows) and rows[index + 1][0] == path:
            joined += " " + rows[index + 1][2][:450]
        for item in [*_eligibility(joined, text), *([] if path in pacts else _penalties(joined))]:
            start, end = item.pop("start"), item.pop("end")
            if start >= len(text):
                continue
            key = (
                item["kind"],
                item["title"],
                item.get("use"),
                item.get("value"),
                item.get("unit"),
                tuple(item.get("amounts", ())),
                item.get("share"),
                tuple(item.get("notes", ())),
            )
            if key in seen:
                continue
            seen.add(key)
            found.append({**item, "source": path, "page": page, "excerpt": joined[start:end].strip()})
    # A clause without a minimum adds nothing when another page prints one.
    exact = {item["kind"] for item in found if item.get("amounts") or item.get("share") or item.get("none")}
    timed = {item["value"] for item in found if item.get("unit")}
    needed = {item["title"] for item in found if item.get("use") == "required"}

    def useful(item):
        if "amounts" in item and item["kind"] in exact:
            part_of_list = bool(item["amounts"]) and any(
                other["kind"] == item["kind"] and set(item["amounts"]) < set(other.get("amounts", ()))
                for other in found
            )
            return bool(item["amounts"] or item["share"]) and not part_of_list
        if item["kind"] == "penalty_rate" and not item["unit"]:
            return item["value"] not in timed
        return not (item.get("use") == "points" and item["title"] in needed)

    return [item for item in found if useful(item)]


# Saved results are only valid for the code that produced them.
RULES_VERSION = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
_CACHE = {}


def pages_key(pages):
    """Identify a set of pages by its content."""
    digest = hashlib.sha256()
    for path, page, text in pages:
        digest.update(f"{path}\0{page}\0{text}\0".encode())
    return digest.hexdigest()


def known(key):
    return key in _CACHE


def remember(key, rules):
    if len(_CACHE) >= 20000:
        _CACHE.clear()
    _CACHE[key] = rules


def cached_requirements(pages):
    """Read each saved set of documents once, because matching looks at every tender."""
    pages = list(pages or [])
    key = pages_key(pages)
    if not known(key):
        remember(key, find_requirements(pages))
    return _CACHE[key]


def euros(amount):
    return f"€{Decimal(amount):,.2f}"


def describe(item):
    """Say what one clause asks for, in plain English."""
    if item.get("none"):
        return "The documents say that nothing is required."
    if item["kind"] == "certificate":
        return "Required to bid" if item["use"] == "required" else "Earns extra points"
    if item["kind"] == "penalty_rate":
        return item["value"] + (f" per {item['unit']}" if item["unit"] else "")
    if item["kind"] == "penalty_cap":
        return f"{item['value']} in total. Read the text: many buyers can end the contract at this level."
    if item["kind"] == "registration":
        return "Registration, check if it applies to you"
    if item["kind"] == "soa":
        return "Works qualification"
    amounts, share = item["amounts"], item["share"]
    parts = []
    if len(amounts) > 1:
        low, high = min(amounts, key=Decimal), max(amounts, key=Decimal)
        parts.append(f"{euros(low)} to {euros(high)}, depending on the lot")
    elif amounts:
        parts.append(euros(amounts[0]))
    elif share == "1":
        parts.append("equal to the value stated in the clause")
    elif share and Decimal(share) < 1:
        parts.append(f"{plain(Decimal(share) * 100)}% of the value stated in the clause")
    elif share:
        parts.append(f"{share} times the value stated in the clause")
    return ", ".join([*parts, *([item["period"]] if item["period"] else []), *item["notes"]])
