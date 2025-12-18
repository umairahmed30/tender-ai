"""Read table cells using the original PDF spacing before lines are flattened."""

import re

CPV = re.compile(r"\bCPV\b", re.I)
CODE = re.compile(r"\b\d{8}(?:\s*[-–]\s*\d\b)?\b")
COLUMN = re.compile(
    r"\b(?:descrizione|description|prestazione|servizi|beni|importo|price|amount|lotto|istat)\b", re.I
)
SECTION = re.compile(r"^\s*(?:\d+\.\d*\s+[A-Z]{3,}|(?i:articolo|section|lotto|tabella)\s+\d+\b)")
EURO_COLUMN = re.compile(r"\b(?:importo|amount|price)\s*\(\s*(?:€|EUR)\s*\)\s*$", re.I)
TOTAL = re.compile(
    r"^(?:valore (?:globale |complessivo )?stimato|estimated (?:total |contract )?value)\b", re.I
)
DECIMAL = re.compile(
    r"(?<![\w.,+-])(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}\b|(?<![\w.,+-])(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}\b"
)


def cpv_codes(rows, index, ocr):
    """Require a nearby label, a complete OCR code or an aligned CPV column."""
    row = rows[index]
    if not re.search(r"\d{8}", row):
        return
    for code in CODE.finditer(row):
        value = re.sub(r"\s", "", code[0]).replace("–", "-")
        if CPV.search(row) or (ocr and "-" in value):
            yield value
            continue
        # Keep the short context for prose. A table heading can span many
        # lines, but must still be on this page and above the same column.
        for distance, prior in enumerate(reversed(rows[max(0, index - 20) : index]), 1):
            header = CPV.search(prior)
            if header:
                if distance <= 5 or (
                    "-" in value
                    and COLUMN.search(prior)
                    and code.start() - 4 <= header.start() <= code.end() + 4
                ):
                    yield value
                break
            if SECTION.match(prior):
                break


def table_total(lines, index):
    """Accept a single decimal total only under an explicit euro column heading."""
    line = lines[index]
    if not TOTAL.match(line) or re.search(r"[$€£%]|\b(?:USD|EUR|GBP|CHF)\b", line, re.I):
        return None
    amounts = DECIMAL.findall(line)
    if len(amounts) != 1 or not line.endswith(amounts[0]):
        return None
    for prior in reversed(lines[max(0, index - 12) : index]):
        if EURO_COLUMN.search(prior):
            return amounts[0]
        if (
            (SECTION.match(prior) and not DECIMAL.search(prior))
            or TOTAL.match(prior)
            or re.search(r"\b(?:USD|GBP)\b|[$£]", prior)
        ):
            break
    return None
