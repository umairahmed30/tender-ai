"""Find Italian tender clauses for common English procurement topics.

This is the cross-lingual bridge for the rule-based prototype: each topic maps
English question words to the Italian phrases that appear in tender documents,
plus "supporting" words used to rank the best passage. The LLM/RAG version
will replace this dictionary, but it establishes the citation format.
"""

import re

# topic -> (English question pattern, Italian anchor pattern, supporting words)
TOPICS = {
    "Turnover": (
        r"turnover|revenue|sales",
        r"fatturato globale|fatturato minimo",
        r"almeno pari|non inferiore|migliori tre",
    ),
    "Previous experience": (
        r"experience|previous work|past contracts",
        r"capacità tecnica e professionale|servizi analoghi|forniture analoghe|contratti analoghi",
        r"aver eseguito|almeno|negli ultimi",
    ),
    "Submission deadline": (
        r"deadline|due date|when.*(?:submit|due)",
        r"termine ultimo|scadenza.*presentazione|termine per la presentazione",
        r"\d{2}/\d{2}/\d{4}|ore \d{1,2}|\d{2}:\d{2}",
    ),
    "Contract penalties": (
        r"penalt(?:y|ies)|fines?|late delivery",
        r"\bpenali\b|una penale|la penale|applicazione di penalità",
        r"ritardo|euro|giornaliera",
    ),
    "Bid guarantee": (
        r"guarantee|bid bond|bid security",
        r"garanzia provvisoria|cauzione provvisoria",
        r"importo|per cento|%",
    ),
    "Site visit": (
        r"site visit|inspection visit",
        r"sopralluogo",
        r"obbligatorio|facoltativo|non è previsto",
    ),
}


def topics_for(question):
    """Return the known topics whose English wording appears in a question."""
    return [
        topic
        for topic, (english, _, _) in TOPICS.items()
        if re.search(r"\b(?:" + english + r")\b", question, re.I)
    ]


def passages(pages, topic, limit=3):
    """Return up to `limit` Italian passages for a topic, one per PDF page.

    A passage is a few lines around the best anchor match. It is scored by the
    number of distinct supporting terms plus repeated anchors, then sorted so
    the strongest evidence and citation come first.
    """
    _, anchor, supporting = TOPICS[topic]
    hits = []
    for path, page, text in pages:
        lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
        best = None
        for i, line in enumerate(lines):
            # Ignore table-of-contents dot leaders; they are not clauses.
            if not re.search(anchor, line, re.I) or re.search(r"\.{4,}", line):
                continue
            excerpt = " ".join(lines[max(0, i - 1) : i + 5])
            score = (
                len(set(re.findall(supporting, excerpt.casefold()))),
                len(re.findall(anchor, excerpt, re.I)),
            )
            if best is None or score > best[0]:
                best = (score, path, page, excerpt)
        if best:
            hits.append(best)
    hits.sort(key=lambda hit: hit[0], reverse=True)
    return [(path, page, excerpt) for _, path, page, excerpt in hits[:limit]]
