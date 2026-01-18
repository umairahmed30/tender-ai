"""Choose the pages an LLM should read for each group of fields.

A page is ranked by the similarity of its best passage to an Italian question, from the
local multilingual model, plus a score for the usual Italian wording of the fact.
"""

import re

from tender_ai.database.notices import is_summary
from tender_ai.database.pages import read_pages
from tender_ai.hybrid.schema import GROUPS
from tender_ai.rag.semantic_search import build_index, search

PER_FIELD = 4
PER_GROUP = 8
# A few saved "pages" are whole spreadsheets or XML files.
MAX_CHARACTERS = 9000

QUESTIONS = {
    "deadline": "Qual è il termine ultimo per la presentazione delle offerte?",
    "contract_value": "Qual è il valore globale stimato dell'appalto?",
    "cpv": "Qual è il codice CPV principale?",
    "turnover": "Quale fatturato globale minimo è richiesto per la capacità economica e finanziaria?",
    "similar_work": "Quali servizi o forniture analoghe sono richiesti per la capacità tecnica e professionale?",
    "penalty_rate": "Quale penale si applica per ogni giorno di ritardo?",
    "penalty_cap": "Qual è il limite massimo complessivo delle penali?",
}
_DATE = r"(?:\d{1,2} ?[./-] ?\d{1,2} ?[./-] ?\d{4}|\d{1,2}°? (?:gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic)\w+ \d{4})"
_EURO = r"(?:€|\beuro\b) ?\d|\d ?(?:€|euro\b)"
_RATE = r"\d ?(?:%|‰)|per mille|per cento|/ ?1000"
# For each field: (weight, wording). The weights add up to 1.
WORDING = {
    "deadline": (
        (0.5, rf"(?:termin|scadenz|entro|pervenire|ricevimento|caricamento).{{0,160}}{_DATE}"),
        (0.3, r"(?:presentazione|ricezione|ricevimento|invio) delle offert|offert\w+.{0,60}entro"),
        (0.2, r"\bore \d{1,2}"),
    ),
    "contract_value": (
        (0.5, rf"valore (?:globale |complessivo |totale )?(?:stimato|dell.appalto).{{0,120}}(?:{_EURO})"),
        (0.3, r"valore globale|valore (?:complessivo|stimato)|base d.asta|base di gara|importo complessivo"),
        (0.2, _EURO),
    ),
    "cpv": ((0.7, r"\bcpv\b.{0,200}\d{8}"), (0.3, r"\b\d{8} ?- ?\d\b")),
    "turnover": (
        (0.4, r"fatturat|volume d.affari|ricavi"),
        (0.3, r"capacit. economic\w+(?: e |-| )?finanziari"),
        (0.3, r"fatturat.{0,300}(?:€|euro|\bpari\b|almeno|non inferiore)|non (?:sono )?(?:richiest|previst)"),
    ),
    "similar_work": (
        (0.4, r"analogh|servizi di punta|contratti? di punta"),
        (0.3, r"capacit. tecnic\w+(?: e |-| )?professional"),
        (0.3, r"analog.{0,300}(?:€|euro|almeno|minimo|non inferiore)|non (?:sono )?(?:richiest|previst)"),
    ),
    "penalty_rate": (
        (0.3, r"\bpenal(?:e|i|it.)\b"),
        (0.4, rf"penal(?:e|i|it.)\b.{{0,250}}(?:{_RATE}|{_EURO})"),
        (0.3, r"giorn\w+ .{0,40}ritardo|ritardo"),
    ),
    "penalty_cap": (
        (0.3, r"\bpenal(?:e|i|it.)\b"),
        (0.7, r"penali.{0,250}(?:10 ?%|per cento)|(?:10 ?%|per cento).{0,120}penali"),
    ),
}


def wording_score(field, text):
    """Return from 0 to 1 how much a page uses the usual wording. Contents lists score 0."""
    if re.search(r"\.{8,}", text) and len(re.findall(r"\.{8,}", text)) > 5:
        return 0.0
    flat = " ".join(text.split())
    return round(sum(weight for weight, words in WORDING[field] if re.search(words, flat, re.I)), 3)


def excerpt(text, fields):
    """Shorten a very long page to the parts around the wording of these fields."""
    if len(text) <= MAX_CHARACTERS:
        return text
    spots = sorted(
        match.start()
        for field in fields
        for _, words in WORDING[field]
        for match in re.finditer(words, text, re.I)
    )
    parts, end, room = [], 0, MAX_CHARACTERS
    for spot in spots or [0]:
        start, stop = max(end, spot - 300), min(len(text), spot + 700)
        if stop <= end:
            continue
        stop = min(stop, start + room)
        if parts and start <= end:
            parts[-1] += text[end:stop]
        else:
            parts.append(text[start:stop])
        room -= stop - max(start, end)
        end = stop
        if room <= 0:
            break
    return "\n[…]\n".join(parts)


def buyer_pages(db, tender_id):
    """Return the saved pages of the buyer's own documents."""
    return [row for row in read_pages(db, tender_id) if not is_summary(row[0])]


def relevant_pages(db, tender_id, encoder=None):
    """Return {group: pages}, best pages first. Without an encoder only the wording counts."""
    saved = buyer_pages(db, tender_id)
    if encoder:
        build_index(db, tender_id, encoder)
        db.commit()  # The LLM takes a while and must not keep others from writing.
    result = {}
    for group, fields in GROUPS.items():
        chosen = {}
        for field in fields:
            similar = {}
            if encoder:
                hits = search(db, QUESTIONS[field], encoder, tender_id=tender_id, top_k=100000)
                similar = {(hit["source"], hit["page"]): hit["semantic_score"] for hit in hits}
            ranked = []
            for path, page, text in saved:
                words = wording_score(field, text)
                meaning = similar.get((path, page), 0.0)
                if words or meaning:
                    ranked.append((round(words + meaning, 4), path, page, text, words, meaning))
            ranked.sort(key=lambda row: (-row[0], row[1], row[2]))
            for place, (score, path, page, text, words, meaning) in enumerate(ranked[:PER_FIELD]):
                entry = chosen.setdefault(
                    (path, page), dict(source=path, page=page, text=text, place=place, found_for={})
                )
                entry["place"] = min(entry["place"], place)
                entry["found_for"][field] = dict(score=score, wording=words, similarity=meaning)
        best = sorted(
            chosen.values(),
            key=lambda entry: (entry["place"], -max(f["score"] for f in entry["found_for"].values())),
        )
        result[group] = [{**entry, "sent": excerpt(entry["text"], fields)} for entry in best[:PER_GROUP]]
    return result
