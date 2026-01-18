"""Name collected files by the heading of their first page.

Downloaded files are saved under a code, such as buyer-b13001f49327da69.pdf. A person
needs to know which one is the Disciplinare. Without a clear heading the name stays.
"""

import re
from collections import Counter
from pathlib import Path

from tender_ai.collector.file_choice import readable_name

# Headings come early on the page. Further down the same words are only references.
LINES = 45
KINDS = (
    ("Disciplinare di gara", r"disciplinare"),
    ("Capitolato", r"capitolato"),
    (
        "Schema di contratto",
        r"(?:schema (?:di |del )(?:contratto|accordo quadro|convenzione)|contratto (?:di |d.)appalto|contratto$)",
    ),
    ("Rettifica", r"(?:avviso (?:di )?)?(?:rettifica|proroga)"),
    ("Chiarimenti", r"(?:chiariment[oi]|quesit[oi]|faq)\b"),
    ("Bando di gara", r"bando"),
    ("Avviso", r"avviso"),
    ("Domanda di partecipazione", r"(?:domanda|istanza)(?: di (?:partecipazione|ammissione))?\b"),
    ("DGUE", r"(?:e-?dgue|espd|documento di gara unico)"),
    ("Offerta economica", r"offerta economica"),
    ("Offerta tecnica", r"offerta tecnica"),
    ("Patto di integrità", r"(?:patto d. ?integrit|protocollo di legalit)"),
    ("DUVRI", r"(?:duvri|documento unico di valutazione)"),
    ("Dichiarazione", r"dichiarazion[ei]"),
    ("Elenco prezzi", r"elenco (?:dei )?prezzi"),
    ("Computo metrico", r"computo metrico"),
    ("Cronoprogramma", r"cronoprogramma"),
    ("Relazione", r"relazione"),
    ("Determina", r"determina(?:zione)?\b"),
    ("TED notice", r"\d+-20\d\d - gara"),
)
# What can stand before the name in a heading: "Allegato 2 –", "Modello 1", "Fac-simile".
_BEFORE = r"(?:(?:allegato|all\.|modello|mod\.|modulo|schema|fac.?simile)(?: (?:[a-z]?\d{0,2}[a-z]?|di|per))?[\s.:)_–-]*)*"


def document_kind(text):
    """Return what a first page calls itself, or "" when that is not clear."""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    for line in [line for line in lines if line][:LINES]:
        for name, words in KINDS:
            match = re.match(rf"{_BEFORE}(?:{words})", line, re.I)
            # "Capitolato e offerta devono essere firmati" is a sentence and not a heading.
            if match and (line[: match.end()].isupper() or len(line) < 70 and line[0].isupper()):
                return name
    return ""


def document_labels(first_pages):
    """Return {path: name to show} for the files of one tender, given {path: first page}."""
    kinds = {
        path: document_kind(text or "") if Path(path).name.startswith("buyer-") else ""
        for path, text in first_pages.items()
    }
    total, seen, labels = Counter(kinds.values()), Counter(), {}
    for path, kind in kinds.items():
        name = readable_name(path)
        if kind and name == Path(path).name:
            seen[kind] += 1
            name = f"{kind} {seen[kind]}" if total[kind] > 1 else kind
        labels[path] = name
    return labels
