"""Produce cited answers over semantically indexed tender pages.

The default path is extractive: retrieve pages with hybrid semantic/lexical
ranking, split them into line-based spans, and select the most relevant spans
with the same multilingual encoder. The optional OpenAI-compatible chat path
is used only when explicitly requested and configured; its citations are
validated against the retrieved pages before the answer is accepted.
"""

import logging
import os
import re
from pathlib import Path

from tender_ai.rag.query import (
    AVOID_PENALTY,
    anchor_match,
    avoid_penalty,
    expand_question,
    fold,
    lexical_score,
)
from tender_ai.rag.semantic_search import dot_product, search

logger = logging.getLogger(__name__)
DEFAULT_MIN_SCORE = 0.25

CONNECTORS = {
    "a",
    "ad",
    "ai",
    "al",
    "alla",
    "allo",
    "and",
    "con",
    "da",
    "dal",
    "dalla",
    "dei",
    "del",
    "della",
    "delle",
    "degli",
    "di",
    "e",
    "for",
    "fra",
    "gli",
    "i",
    "il",
    "in",
    "la",
    "le",
    "lo",
    "nel",
    "nella",
    "of",
    "o",
    "or",
    "per",
    "su",
    "the",
    "to",
    "tra",
    "un",
    "una",
    "uno",
}


def citation_entry(hit, excerpt=None):
    """Build a JSON-friendly citation object from a retrieved hit."""
    return {
        "source": hit["source"],
        "page": hit["page"],
        "label": hit["label"],
        "excerpt": " ".join((excerpt or hit["text"]).split())[:500],
        "score": hit["score"],
    }


def split_sentences(text):
    """Split page text into candidate sentences."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", str(text or ""))
    return [part.strip() for part in parts if len(part.strip()) >= 20]


ABBREVIATIONS = {
    "€",
    "$",
    "%",
    "a",
    "agg",
    "art",
    "artt",
    "c",
    "cod",
    "comma",
    "d",
    "ecc",
    "es",
    "ii",
    "l",
    "lett",
    "lgs",
    "mm",
    "n",
    "nn",
    "p",
    "pag",
    "rev",
    "ss",
}
NUMBERED = re.compile(r"(?:^|\s)\d+\.$")


def has_hint(text, hint):
    """Return whether ``text`` contains the topic's expected value pattern."""
    return bool(hint and re.search(hint, text, re.I))


def text_blocks(text):
    """Group non-empty lines into blocks separated by blank lines."""
    blocks = []
    current = []
    for raw in str(text or "").splitlines():
        line = " ".join(raw.split())
        if not line:
            if current:
                blocks.append(current)
                current = []
            continue
        if re.search(r"\.{4,}", line):
            # Table-of-contents rows are not clauses.
            if current:
                blocks.append(current)
                current = []
            continue
        current.append(line)
    if current:
        blocks.append(current)
    return blocks


def join_wrapped(lines):
    """Join lines that are wrapped continuations within one block.

    Table rows usually keep their own line (the next row starts uppercase),
    while PDF-wrapped prose continues on a line starting lowercase, a digit
    or after a connector such as "della" or "del".
    """
    chunks = []
    for line in lines:
        if chunks:
            previous = chunks[-1]
            last_word = previous.split()[-1].casefold()
            continues = not re.search(r"[.!?:;]$", previous) and (
                line[0].islower() or line[0].isdigit() or line[0] in '("[“' or last_word in CONNECTORS
            )
            if continues:
                chunks[-1] = f"{previous} {line}"
                continue
        chunks.append(line)
    return chunks


def split_sentences_reflowed(text):
    """Split a prose chunk into sentences without breaking abbreviations."""
    fragments = re.split(r"(?<=[.!?])\s+", text)
    sentences = []
    for fragment in fragments:
        fragment = fragment.strip()
        if not fragment:
            continue
        if sentences:
            previous = sentences[-1]
            stripped = previous.rstrip(".")
            last_token = stripped.split()[-1] if stripped.split() else ""
            # "dell'art.", "(d.a." and dotted acronyms such as "A.R.AL." are
            # still abbreviations even with an apostrophe, bracket or dots.
            token = last_token.lstrip('("[“')
            last_word = re.split(r"['’]", token)[-1].casefold()
            dotted = "." in token and re.fullmatch(r"[\w.]+", token) is not None
            if NUMBERED.search(previous) or last_word in ABBREVIATIONS or dotted:
                sentences[-1] = f"{previous} {fragment}"
                continue
        sentences.append(fragment)
    return sentences


def candidate_spans(text, expansion):
    """Build complete-sentence and table-row answer candidates from a page."""
    spans = []
    seen = set()
    for block in text_blocks(text):
        for chunk in join_wrapped(block):
            for span in split_sentences_reflowed(chunk):
                if len(span) < 8:
                    continue
                key = fold(span)
                if not key or key in seen:
                    continue
                seen.add(key)
                spans.append(span)
    return spans


def is_redundant(span, selected):
    """Skip a span when it repeats or is contained in an already selected span."""
    folded = fold(span)
    for chosen in selected:
        other = fold(chosen[0])
        if folded in other or other in folded:
            return True
    return False


def extractive_answer(question, hits, encoder, max_sentences=1):
    """Select the most relevant cited span(s) from the top retrieved pages."""
    expansion = expand_question(question)
    terms, hint = expansion.terms, expansion.hint
    candidates = []
    seen = set()
    for hit in hits[:10]:
        for span in candidate_spans(hit["text"], expansion):
            key = fold(span)
            if key in seen:
                continue
            seen.add(key)
            candidates.append((span, hit))
    if not candidates:
        top = hits[0]
        return top["text"][:500], [citation_entry(top)]

    vectors = encoder.encode([question] + [span for span, _ in candidates])
    query_vector = vectors[0]
    similarities = [dot_product(vector, query_vector) for vector in vectors[1:]]
    semantic_weight = 0.75 if expansion.topic else 1.0
    ranked = []
    for index, (span, hit) in enumerate(candidates):
        lexical = lexical_score(span, terms)
        anchored = anchor_match(span, expansion.anchor)
        strong = bool(expansion.strong_anchor and re.search(expansion.strong_anchor, fold(span)))
        hinted = anchored and has_hint(span, hint)
        incomplete = bool(re.search(r"[,\-\u2014]$", span.rstrip()))
        revised = "rev" in Path(hit["source"]).stem.casefold()
        combined = (
            semantic_weight * similarities[index]
            + 0.6 * lexical
            + (0.2 if anchored else 0.0)
            + (0.5 if strong else 0.0)
            + (0.5 if hinted else 0.0)
            + 0.05 * hit["score"]
            + (0.08 if revised else 0.0)
            - AVOID_PENALTY * avoid_penalty(span, expansion.avoid)
            - (0.5 if incomplete else 0.0)
        )
        ranked.append((combined, span, hit))
    ranked.sort(key=lambda entry: -entry[0])

    selected = []
    for _score, span, hit in ranked:
        if is_redundant(span, selected):
            continue
        selected.append((span, hit))
        if len(selected) >= max_sentences:
            break

    parts = []
    citations = []
    for span, hit in selected:
        parts.append(f"{span} [{hit['label']}]")
        citations.append(citation_entry(hit, span))
    return " ".join(parts), citations


def llm_configured():
    """Return whether an OpenAI-compatible chat endpoint is configured."""
    return bool(os.getenv("TENDER_LLM_API_KEY") and os.getenv("TENDER_LLM_MODEL"))


def has_valid_citation(answer, hits):
    """Require at least one cited file name and matching page from the hits."""
    for hit in hits:
        name = Path(hit["source"]).name
        if name in answer and re.search(rf"\bp\.?\s*{hit['page']}\b", answer, re.I):
            return True
    return False


def llm_answer(question, hits, request=None):
    """Generate an answer with an optional OpenAI-compatible endpoint."""
    import requests

    base_url = os.getenv("TENDER_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    endpoint = base_url + "/chat/completions"
    context = "\n\n".join(
        f"[{index}] {hit['source']}, page {hit['page']} (similarity {hit['score']:.3f})\n{hit['text']}"
        for index, hit in enumerate(hits, 1)
    )
    body = {
        "model": os.getenv("TENDER_LLM_MODEL"),
        "temperature": 0,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You answer questions about Italian tender documents. Use only the supplied "
                    "passages. Cite every claim with the file name and page in the form "
                    "[filename, p. N]. If the passages do not answer the question, say that there "
                    "is not enough evidence."
                ),
            },
            {"role": "user", "content": f"Question: {question}\n\nPassages:\n{context}"},
        ],
    }
    headers = {
        "Authorization": f"Bearer {os.getenv('TENDER_LLM_API_KEY')}",
        "Content-Type": "application/json",
    }
    try:
        if request is None:
            response = requests.post(endpoint, headers=headers, json=body, timeout=60)
        else:
            response = request(endpoint, headers=headers, json=body, timeout=60)
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"].strip()
    except Exception as exc:  # network, schema or provider errors fall back to extractive
        logger.warning("LLM answer failed, falling back to extractive answer: %s", exc)
        return None
    if not has_valid_citation(answer, hits):
        logger.warning("LLM answer lacked a valid page citation, falling back to extractive answer.")
        return None
    return answer


def answer_question(
    db,
    question,
    encoder,
    *,
    tender_id=None,
    top_k=5,
    min_score=DEFAULT_MIN_SCORE,
    use_llm=False,
    request=None,
):
    """Retrieve passages and return a cited answer or an explicit refusal."""
    hits = search(db, question, encoder, tender_id=tender_id, top_k=top_k)
    top_semantic = hits[0]["semantic_score"] if hits else None
    top_lexical = hits[0]["lexical_score"] if hits else 0.0
    expansion = expand_question(question)
    off_topic = expansion.topic is None and top_lexical < 0.15 and (top_semantic or 0.0) < 0.55
    if not hits or (top_semantic < min_score and top_lexical < 0.25) or off_topic:
        return {
            "question": question,
            "answer": "Not enough evidence in the indexed documents to answer this question.",
            "mode": "refusal",
            "low_confidence": True,
            "top_score": hits[0]["score"] if hits else None,
            "citations": [],
            "passages": hits,
        }

    answer_text = None
    mode = "extractive"
    if use_llm and llm_configured():
        answer_text = llm_answer(question, hits, request=request)
        if answer_text:
            mode = "llm"
    if answer_text:
        citations = []
        for hit in hits:
            name = Path(hit["source"]).name
            if name in answer_text and re.search(rf"\bp\.?\s*{hit['page']}\b", answer_text, re.I):
                citations.append(citation_entry(hit))
    else:
        answer_text, citations = extractive_answer(question, hits, encoder)
        # If the optional LLM was requested but failed, surface that honestly.
        if use_llm and llm_configured():
            mode = "extractive_fallback"
    return {
        "question": question,
        "answer": answer_text,
        "mode": mode,
        "low_confidence": False,
        "top_score": hits[0]["score"],
        "citations": citations,
        "passages": hits,
    }
