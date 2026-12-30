"""Find the lots of a tender: number, amounts and deadline, each with its page.

Amounts are only used when the page says which lot they belong to. When two places give a lot
different amounts under the same name, both are kept and a person has to choose.
"""

import re

from tender_ai.extraction.deadlines import DATE, normalize_date
from tender_ai.extraction.extract import DEADLINE, MONEY, OTHER_DATE, amount_key

NUMBER = r"(?:n(?:\.|°|r\.?|umero)?\s*°?\s*)?(\d{1,3})\b(?![.,]\d)"
HEADING = re.compile(rf"^\W*lotto\s+{NUMBER}", re.I)
# "Lotto | Voci di costo | Importi" and below it "3 | Importo a base d'asta | € 10.000,00".
TABLE_HEAD = re.compile(r"^\W*(?:n\.?\s*)?lotto\s+\S*\s*(?:voci|descrizione|oggetto|importo|valore)", re.I)
TABLE_ROW = re.compile(r"^\W*(\d{1,3})\s+(?=\D{3})")
BASE = re.compile(
    r"importo\s+(?:\w+\s+){0,2}(?:a\s+)?base\s+(?:d['’]\s*asta|di\s+gara)|a base d['’]asta", re.I
)
VALUE = re.compile(r"valore\s+(?:globale\s+|complessivo\s+|massimo\s+)*stimato|importo\s+complessivo", re.I)
AMOUNT_HEAD = re.compile(r"\blott[oi]\b.*\b(?:importo|valore|base)\b|^(?:importo|valore)\b", re.I)
NOT_LOT = re.compile(
    r"garanzi|cauzion|fatturato|contribut|manodopera|sicurezza|interferenz|requisit|penal", re.I
)
CIG = re.compile(r"\bCIG\b\W{0,6}([A-Z0-9]{10})\b")
MAX_LOTS = 200


def _euros(text):
    return str(amount_key(text))


def _in_amount_table(lines, index):
    """A row of a list of lots counts only when the head of the table says that it holds amounts."""
    for prior in reversed(lines[max(0, index - 12) : index]):
        if NOT_LOT.search(prior):
            return False
        if AMOUNT_HEAD.search(prior) and not MONEY.search(prior):
            return True
    return False


def find_lots(pages):
    """Return [{lot, amounts, deadlines, cig}], sorted by number. Amounts and deadlines hold their place."""
    lots = {}

    def lot(number):
        return lots.setdefault(int(number), dict(lot=int(number), cig="", amounts=[], deadlines=[]))

    def add(number, key, value, name, place):
        entries = lot(number)[key]
        if not any(old["value"] == value and old["name"] == name for old in entries):
            entries.append(dict(name=name, value=value, **place))

    file, current, table, since = None, None, False, 0
    for source, page, text in pages:
        lines = [" ".join(line.split()) for line in str(text).splitlines() if line.strip()]
        if source != file:
            file, current, table = source, None, False
        # The table of a lot can go on at the top of the next page.
        since = -8
        for index, line in enumerate(lines):
            if TABLE_HEAD.match(line):
                current, table, since = None, True, index
                continue
            if heading := HEADING.match(line):
                current, table, since = int(heading[1]), False, index
            elif table and (row := TABLE_ROW.match(line)) and MONEY.search(line):
                current, since = int(row[1]), index
            if current is None or not 0 < current <= MAX_LOTS or index - since > 14:
                continue
            if cig := CIG.search(line):
                lot(current)["cig"] = lot(current)["cig"] or cig[1]
            after = lines[index + 1] if index + 1 < len(lines) else ""
            place = dict(source=str(source), page=page)
            if (
                heading
                and DEADLINE.search(line)
                and (date := DATE.search(line))
                and not OTHER_DATE.search(line)
            ):
                if value := normalize_date(date, line[: date.start()]):
                    add(current, "deadlines", value, "Deadline for offers", {**place, "excerpt": line[:300]})
            amounts = MONEY.findall(line)
            whole = line
            label = VALUE.search(line) or BASE.search(line)
            # The amount can stand alone on the next line.
            if label and not amounts and (alone := MONEY.fullmatch(after)):
                amounts, whole = [alone[0]], f"{line} {after}"
            if NOT_LOT.search(line) or len(amounts) != 1:
                continue
            if VALUE.search(line):
                name = "Estimated value"
            elif BASE.search(line):
                name = "Starting price"
            elif index == since and _in_amount_table(lines, index):
                name = "Amount"
            else:
                continue
            excerpt = whole if index == since else f"Lotto {current} … {whole}"
            add(current, "amounts", _euros(amounts[0]), name, {**place, "excerpt": excerpt[:300]})
    found = [entry for entry in lots.values() if entry["amounts"] or entry["deadlines"] or entry["cig"]]
    # One lot alone is the whole tender, or a number that only looks like a lot.
    return sorted(found, key=lambda entry: entry["lot"]) if len(found) > 1 else []


def unclear(entries):
    """True when one lot has several values under the same name."""
    names = [entry["name"] for entry in entries]
    return len(set(names)) < len(names)
