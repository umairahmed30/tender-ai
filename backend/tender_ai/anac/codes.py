"""Turn ANAC's words into the codes that the rest of the program uses.

ANAC writes "Servizi di pulizia" and "SESTU" where TED gives the codes 90910000 and ITG2F.
Both lists were made from ANAC's official code tables (github.com/anticorruzione/npa).
"""

import csv
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).parent


@lru_cache
def table(name, words, code):
    """Read a table once and return {words: code}. Upper and lower case do not matter."""
    with (FOLDER / name).open(encoding="utf-8", newline="") as stream:
        found = {}
        for row in csv.DictReader(stream):
            found.setdefault(row[words].casefold(), row[code])
        return found


def cpv_code(words):
    """Return the CPV code for the official description of a kind of work, or ""."""
    return table("cpv.csv", "words", "code").get(" ".join((words or "").split()).casefold(), "")


def place_code(name):
    """Return the NUTS code of a province or region. A town gives the code of its region."""
    return table("places.csv", "place", "code").get(" ".join((name or "").split()).casefold(), "")
