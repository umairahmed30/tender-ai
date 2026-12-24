"""Query understanding for cross-lingual retrieval over Italian tender pages.

The local sentence encoder handles semantic matches in any language. This
module adds a small, transparent layer for common procurement questions: it
detects the topic, expands English wording into Italian tender phrases and
words, and returns an optional regex "hint" that a good passage should contain
(a date for deadlines, an amount for values, a CPV code, and so on). Keeping
this layer lexical makes retrieval behaviour easy to inspect and evaluate.
"""

import re
import unicodedata
from typing import NamedTuple

# First matching topic wins for the value hint, so list specific intents first.
TOPICS = {
    "clarification_deadline": {
        "anchor": r"chiariment[oi]|quesit[oi]",
        "pattern": r"\b(?:clarification|clarifications|chiarimenti|quesiti)\b",
        "phrases": [
            "termine ultimo per la richiesta di chiarimenti",
            "termine per la richiesta di chiarimenti",
            "richiesta di chiarimenti",
            "richieste di chiarimenti",
            "sezione chiarimenti",
        ],
        "words": ["chiarimenti", "chiarimento", "quesiti", "richiesta", "termine", "data", "orario"],
        "avoid": ["presentazione delle offerte", "caricamento telematico", "busta telematica"],
        "hint": r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b",
    },
    "deadline": {
        "anchor": r"termine ultimo|termine per il ricevimento|termine per la presentazione|presentazione delle offerte|presentazione dell offerta|scadenza delle offerte|scadenza del termine|scadenz[ae]|entro il|timing di gara|fine periodo per il caricamento|ricevimento delle offerte",
        "pattern": r"\b(?:deadline|due date|submit(?:ted|ting)?|submission|scadenza|termin[ei])\b",
        "phrases": [
            "termine ultimo",
            "termine per il ricevimento delle offerte",
            "termine per il ricevimento",
            "termine per la presentazione delle offerte",
            "termine per la presentazione",
            "presentazione delle offerte",
            "presentazione dell offerta",
            "scadenza delle offerte",
            "scadenza del termine",
            "timing di gara",
            "fine periodo per il caricamento",
        ],
        "words": [
            "termine",
            "scadenza",
            "presentazione",
            "offerta",
            "offerte",
            "ricevimento",
            "caricamento",
            "ultimo",
            "periodo",
            "data",
            "orario",
        ],
        "avoid": [
            "chiarimenti",
            "apertura seduta",
            "seduta pubblica",
            "ricorso",
            "presentazione del ricorso",
            "commissione giudicatrice",
            "nominata dopo",
            "scaduto",
            "rendicontazione",
            "decorre dalla data",
        ],
        "hint": r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b",
    },
    "cpv": {
        "anchor": r"codice cpv|cpv principale|\bcpv\b",
        "pattern": r"\bcpv\b",
        "phrases": ["codice cpv", "cpv principale"],
        "words": ["cpv", "codice"],
        "avoid": [],
        "hint": r"\b\d{8}(?:\s*[-\u2013]\s*\d)?\b",
    },
    "turnover": {
        "anchor": r"fatturato globale|fatturato minimo|migliori tre anni|capacita economica e finanziaria",
        "pattern": r"\b(?:turnover|revenue|sales|fatturato)\b",
        "phrases": [
            "fatturato globale",
            "fatturato minimo",
            "migliori tre anni",
            "capacità economica e finanziaria",
        ],
        "words": ["fatturato", "globale", "minimo", "specifico", "turnover", "ricavi", "importo", "anni"],
        "avoid": ["servizi analoghi", "servizio analogo", "capacità tecnica e professionale"],
        "hint": r"€|\beuro\b|\bEUR\b",
    },
    "value": {
        "anchor": r"valore massimo stimato|valore stimato|importo a base di gara|base d asta|totale escluso iva|importo complessivo dell appalto|importo complessivo|importo massimo|valore totale|corrispettivo",
        "strong_anchor": r"importo complessivo dell appalto|valore complessivo di spesa|valore complessivo del servizio|valore massimo stimato",
        "pattern": r"\b(?:value|budget|amount|worth|price|importo|valore|corrispettivo|spesa)\b",
        "phrases": [
            "importo a base di gara",
            "base d asta",
            "valore stimato",
            "valore massimo stimato",
            "valore massimo stimato dell appalto",
            "valore massimo stimato del presente contratto",
            "valore complessivo dell appalto",
            "totale escluso iva",
            "importo massimo",
            "importo complessivo",
            "importo complessivo dell appalto",
        ],
        "words": [
            "importo",
            "valore",
            "prezzo",
            "euro",
            "iva",
            "base",
            "asta",
            "stimato",
            "complessivo",
            "massimo",
            "escluso",
        ],
        "avoid": [
            "margine di agenzia",
            "costo del lavoro stimato",
            "costo stimato della manodopera",
            "incluso il costo",
        ],
        "hint": r"€|\beuro\b|\bEUR\b",
    },
    "guarantee": {
        "anchor": r"garanzia provvisoria|cauzione provvisoria|garanzia definitiva",
        "pattern": r"\b(?:guarantee|bond|deposit|garanzia|cauzione)\b",
        "phrases": [
            "garanzia provvisoria",
            "garanzia provvisoria pari a",
            "cauzione provvisoria",
            "garanzia definitiva",
        ],
        "words": ["garanzia", "cauzione", "provvisoria", "definitiva"],
        "avoid": [],
        "hint": r"€|\d+(?:[.,]\d+)?\s*%",
    },
    "penalties": {
        "anchor": r"in caso di ritardo|per ogni giorno di ritardo|penale|penali|sanzione pecuniaria|penale giornaliera|applicazione di penalita",
        "pattern": r"\b(?:penalt(?:y|ies)|fines?|sanzione|penale|penali)\b",
        "phrases": [
            "in caso di ritardo",
            "per ogni giorno di ritardo",
            "penale pari a",
            "penale pari ad euro",
            "sanzione pecuniaria",
            "penale giornaliera",
            "applicazione di penalità",
            "una penale",
        ],
        "words": ["penale", "penali", "sanzione", "ritardo", "giorno", "giornaliera"],
        "avoid": ["pena di esclusione", "garanzia provvisoria", "cauzione provvisoria"],
        "hint": r"€|\beuro\b|\d+(?:[.,]\d+)?\s*%",
    },
    "duration": {
        "anchor": r"durata del|durata dell|durata pari|durata complessiva|\bdurata\b",
        "pattern": r"\b(?:duration|how long|durata|mesi|anni)\b",
        "phrases": [
            "durata del presente appalto",
            "durata del contratto",
            "durata dell appalto",
            "durata del servizio",
            "durata",
        ],
        "words": ["durata", "mesi", "giorni", "anni", "periodo"],
        "avoid": [],
        "hint": r"\b\d+[^\n.]{0,50}?\b(?:mesi|giorni|anni)\b",
    },
    "cig": {
        "anchor": r"codice identificativo di gara|\bcig\b",
        "pattern": r"\bcig\b",
        "phrases": ["codice identificativo di gara", "cig"],
        "words": ["cig", "codice", "identificativo", "gara"],
        "avoid": [],
        "hint": r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{10}\b",
    },
    "site_visit": {
        "anchor": r"sopralluogo|sopralluoghi",
        "pattern": r"\b(?:site visit|inspection visit|sopralluogo)\b",
        "phrases": ["sopralluogo", "sopralluoghi"],
        "words": ["sopralluogo", "previsto", "obbligatorio", "facoltativo"],
        "avoid": [],
        "hint": r"non è previsto|obbligatorio|facoltativo|sopralluogo",
    },
    "experience": {
        "anchor": r"capacita tecnica e professionale|servizi analoghi|forniture analoghe|contratti analoghi|aver eseguito",
        "pattern": r"\b(?:experience|previous work|past contracts|servizi analoghi|esperienza)\b",
        "phrases": [
            "capacità tecnica e professionale",
            "servizi analoghi",
            "forniture analoghe",
            "contratti analoghi",
        ],
        "words": ["esperienza", "servizi", "analoghi", "eseguito", "ultimi", "anni"],
        "avoid": [],
        "hint": None,
    },
    "ilo": {
        "anchor": r"convenzion[ei].{0,40}ilo|convenzioni fondamentali|\bilo\b",
        "pattern": r"\b(?:ilo|oil)\b|international labour organization",
        "phrases": [
            "convenzioni fondamentali dell ilo",
            "convenzione ilo",
            "organizzazione internazionale del lavoro",
        ],
        "words": ["ilo", "oil", "convenzione", "convenzioni", "lavoro"],
        "avoid": [],
        "hint": r"\bn[°º]?\s*(?:29|87|98|100|105|111|131|138|155|182)\b",
    },
    "subject": {
        "anchor": r"articolo 1 oggetto|oggetto dell appalto|oggetto del presente contratto|oggetto della procedura|oggetto principale|ha per oggetto|affidamento del servizio|servizio di trasporto|procedura aperta",
        "strong_anchor": r"articolo 1 oggetto|oggetto principale dell appalto|ha per oggetto",
        "pattern": r"\b(?:subject|scope|object|oggetto)\b|what is the tender about",
        "phrases": [
            "oggetto dell appalto",
            "oggetto principale dell appalto",
            "oggetto del presente contratto",
            "oggetto del presente appalto",
            "oggetto della procedura",
            "oggetto principale",
            "oggetto del contratto",
            "articolo 1 oggetto",
            "ha per oggetto",
            "affidamento del servizio",
            "servizio di trasporto",
        ],
        "words": [
            "oggetto",
            "appalto",
            "contratto",
            "servizio",
            "fornitura",
            "procedura",
            "affidamento",
        ],
        "avoid": [],
        "hint": None,
    },
}

PHRASE_WEIGHT = 4
WORD_WEIGHT = 1
EXTRA_WORD_WEIGHT = 0.5
AVOID_PENALTY = 0.55


class Expansion(NamedTuple):
    """Weighted query expansion, expected-value hint and topic metadata."""

    terms: dict
    hint: str | None
    topic: str | None
    avoid: tuple
    anchor: str | None
    strong_anchor: str | None = None


STOPWORDS = {
    "what",
    "when",
    "where",
    "which",
    "who",
    "whose",
    "does",
    "with",
    "from",
    "this",
    "that",
    "these",
    "those",
    "tender",
    "please",
    "how",
    "much",
    "many",
    "the",
    "and",
    "for",
    "are",
    "was",
    "were",
    "will",
    "would",
    "should",
    "could",
    "have",
    "has",
    "had",
    "about",
    "into",
    "there",
    "their",
    "they",
    "them",
    "you",
    "your",
    "is",
    "of",
    "to",
    "in",
    "on",
    "an",
    "a",
    "or",
    "be",
    "by",
    "it",
    "its",
    "any",
    "can",
    "must",
    "need",
    "required",
    "apply",
    "applies",
    "qual",
    "quale",
    "quali",
    "cosa",
    "come",
    "quando",
    "dove",
    "per",
    "della",
    "delle",
    "degli",
    "dei",
    "del",
    "che",
    "non",
    "sono",
    "essere",
    "viene",
    "nella",
    "nelle",
    "con",
    "una",
    "uno",
    "gli",
    "le",
    "lo",
    "la",
    "il",
    "di",
    "da",
    "a",
    "e",
    "o",
    "al",
    "alla",
    "allo",
    "ai",
    "agli",
}


def fold(text):
    """Lowercase, strip accents and keep only alphanumeric tokens."""
    text = unicodedata.normalize("NFKD", str(text or "").casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def expand_question(question):
    """Return weighted expansion terms, value hint, topic and avoided phrases.

    ``terms`` maps folded Italian phrases/words (and leftover question words)
    to weights; ``hint`` is a regex that a strong passage should contain, or
    ``None`` when no topic-specific pattern is known. ``avoid`` lists phrases
    that usually indicate a different answer (for example a clarification
    deadline when the user asked for the bid submission deadline).
    """
    raw = str(question or "")
    lowered = raw.casefold()
    terms = {}
    hint = None
    topic = None
    avoid = ()
    anchor = None
    strong_anchor = None
    for name, data in TOPICS.items():
        if re.search(data["pattern"], lowered, re.I):
            if topic is None:
                topic = name
                hint = data["hint"]
                avoid = tuple(fold(phrase) for phrase in data.get("avoid", ()))
                anchor = data.get("anchor")
                strong_anchor = data.get("strong_anchor")
            # Combine expansions from matching topics; the first topic keeps
            # hint and avoid priority.
            for phrase in data["phrases"]:
                key = fold(phrase)
                terms[key] = max(terms.get(key, 0), PHRASE_WEIGHT)
            for word in data["words"]:
                key = fold(word)
                terms[key] = max(terms.get(key, 0), WORD_WEIGHT)
    if topic == "guarantee":
        if re.search(r"\b(?:performance|definitive|definitiva)\b", lowered):
            strong_anchor = r"garanzia definitiva"
        elif re.search(r"\b(?:bid|provisional|provvisoria)\b", lowered):
            strong_anchor = r"garanzia provvisoria|cauzione provvisoria"
    for token in fold(raw).split():
        if len(token) >= 4 and not token.isdigit() and token not in STOPWORDS:
            terms[token] = max(terms.get(token, 0), EXTRA_WORD_WEIGHT)
    terms = {term: weight for term, weight in terms.items() if term}
    return Expansion(terms, hint, topic, avoid, anchor, strong_anchor)


def lexical_score(text, terms):
    """Weighted share of expansion terms that appear as whole words in ``text``."""
    if not terms:
        return 0.0
    folded = fold(text)
    total = sum(terms.values())
    matched = sum(
        weight
        for term, weight in terms.items()
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", folded)
    )
    return matched / total


def matched_weight(text, terms):
    """Raw weight of expansion terms present in ``text`` (for context merging)."""
    if not terms:
        return 0.0
    folded = fold(text)
    return sum(
        weight
        for term, weight in terms.items()
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", folded)
    )


def avoid_penalty(text, avoid):
    """Count the avoided phrases present in ``text``."""
    if not avoid:
        return 0
    folded = fold(text)
    return sum(1 for phrase in avoid if re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", folded))


def anchor_match(text, anchor):
    """Return whether the topic's Italian anchor wording appears in ``text``."""
    if not anchor:
        return False
    return bool(re.search(anchor, fold(text)))
