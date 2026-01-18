"""Recognise one TED tender in a list of tenders on a buyer's website.

Many notices link only to the start page of a portal. Portals shorten titles,
add words such as "procedura aperta" and sometimes move the deadline before
TED does, so an exact comparison misses most of them. A tender is accepted
only when its title and at least one of buyer or deadline agree, and no other
entry fits almost as well.
"""

import re
import unicodedata
from html import unescape

# Words in nearly every Italian tender title. They say nothing about which tender it is.
COMMON = frozenset(
    """accordo affidamento affidare amministrazione anni annuale aperta aperto appalto appalti articolo avente
    azienda aziende combinato comma comune comunale comunali comuni comunitaria conclusione criterio dalla dalle
    decreto degli della delle dell dello disposto durata economicamente europea europeo eventuale favore fornitura
    forniture gara gare gestione importo indizione intero lavori legge legislativo lettera lotti lotto mediante
    mesi miglior nazionale nella nelle oggetto offerta operatore operatori opzione ordinaria pari parte periodo
    piattaforma presso procedura procedure proroga pubblica pubblici pubblico quadro regione regionale relativa
    relativi relativo rinnovo sensi servizi servizio soglia sopra sotto stipula suddivisa suddiviso sulla sulle
    superiore telematica telematico unico vantaggiosa valore dlgs""".split()
)
# Legal forms and offices that differ between two spellings of one buyer.
BUYER_NOISE = frozenset(
    "azienda comune della delle dell degli ente provincia regione societa citta srl spa scarl".split()
)

# Every code can cost one search, and one lot is enough to find a tender.
MAX_CODES = 3


def plain_words(text):
    """Split a text into lowercase words without accents."""
    text = unicodedata.normalize("NFKD", unescape(str(text or "")).casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c)))


def telling_words(text):
    """Return the words of a title that help to tell tenders apart. Years do not."""
    return {
        word
        for word in plain_words(text)
        if word not in COMMON
        and not re.fullmatch(r"(19|20)\d\d", word)
        and (len(word) >= 4 or (len(word) >= 3 and re.search(r"\d", word)))
    }


def _texts(value):
    """Flatten TED's text, list and language-map fields. Italian comes first."""
    if isinstance(value, dict):
        value = value.get("ita") or next(iter(value.values()), "")
    return [str(item) for item in value] if isinstance(value, list) else [str(value)] if value else []


def titles(notice):
    """Return the texts that can name a tender, the best first."""
    notice = notice or {}
    # TED writes "Italia – kind of work – title", and the title can hold dashes too.
    found = [text.split(" – ", 2)[-1] for text in _texts(notice.get("notice-title"))]
    found += _texts(notice.get("title-lot"))[:1]
    if not any(len(telling_words(text)) >= 2 for text in found):
        found += [text[:400] for text in _texts(notice.get("description-proc"))[:1]]
    return list(dict.fromkeys(text for text in found if telling_words(text)))


def deadlines(notice):
    """Return the deadlines of a notice as ISO dates."""
    return {text[:10] for text in _texts((notice or {}).get("deadline-receipt-tender-date-lot"))}


def iso_date(text):
    """Read the first date in a text, written as 31/12/2026 or 2026-12-31."""
    if match := re.search(r"\b(\d{2})/(\d{2})/(\d{4})\b", text or ""):
        return f"{match[3]}-{match[2]}-{match[1]}"
    match = re.search(r"\b\d{4}-\d{2}-\d{2}\b", text or "")
    return match[0] if match else ""


def codes(notice):
    """Return the CIG codes of a tender. A website that shows one of them shows this tender."""
    found = list((notice or {}).get("cig") or [])
    # Some buyers write the code into the title.
    for title in titles(notice):
        found += re.findall(r"\b(?=[A-Z]*\d)[A-Z0-9]{10}\b", title)
    return list(dict.fromkeys(found))[:MAX_CODES]


def buyers(notice):
    return _texts((notice or {}).get("buyer-name"))


def same_buyer(notice, name):
    """True when most telling words of the shorter buyer name are in the other one."""
    found = {word for word in plain_words(name) if len(word) > 2} - BUYER_NOISE
    for buyer in buyers(notice):
        wanted = {word for word in plain_words(buyer) if len(word) > 2} - BUYER_NOISE
        shorter = min(len(found), len(wanted))
        if shorter and len(found & wanted) / shorter >= 0.6:
            return True
    return False


def likeness(notice, title):
    """Return how well a title fits (0 to 1) and how many telling words it shares."""
    found = telling_words(title)
    best = (0.0, 0)
    for text in titles(notice):
        wanted = telling_words(text)
        shared = len(found & wanted)
        if shared:
            # Either side may be shortened, so compare with the shorter one.
            best = max(best, (shared / min(len(found), len(wanted)), shared))
    return best


def points(notice, title, buyer="", deadline=""):
    """Score one entry of a portal, or return None when it is not this tender."""
    score, shared = likeness(notice, title)
    buyer_fits = bool(buyer) and same_buyer(notice, buyer)
    date_fits = bool(deadline) and iso_date(deadline) in deadlines(notice)
    if (buyer_fits and date_fits and score >= 0.5) or (
        score >= 0.8 and shared >= 3 and (buyer_fits or date_fits)
    ):
        return score + 0.3 * buyer_fits + 0.3 * date_fits
    return None


def pick(notice, entries):
    """Choose the one matching entry from (key, title, buyer, deadline) tuples.

    Returns its key, or None when nothing fits or two entries fit about equally well.
    """
    scores = {}
    for key, title, buyer, deadline in entries:
        value = points(notice, title, buyer, deadline)
        if value is not None:
            scores[key] = max(value, scores.get(key, 0))
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    if not ranked or (len(ranked) > 1 and ranked[0][1] - ranked[1][1] < 0.1):
        return None
    return ranked[0][0]


def search_words(notice, count=3):
    """Return the longest telling words of the title, in the spelling of the notice."""
    words = []
    for title in titles(notice):
        spelled = {word for word in re.findall(r"[^\W_]+", title.casefold()) if telling_words(word)}
        words += sorted(spelled, key=lambda word: (-len(word), word))
    return list(dict.fromkeys(words))[:count]
