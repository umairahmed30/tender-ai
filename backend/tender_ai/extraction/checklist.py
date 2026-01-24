"""Local, source-linked bidding checklist for Italian and English procurement documents."""

import os
import re
from pathlib import Path
from urllib.parse import quote

TOPICS = {
    "documents": "Bid documents",
    "financial": "Financial requirements",
    "technical": "Experience and technical requirements",
    "certifications": "Certifications",
    "guarantee": "Bid guarantee",
    "duration": "Contract duration",
    "evaluation": "Evaluation criteria",
    "submission": "Submission method",
    "visit": "Site visit",
}
DOCS = {
    "Application form": r"domanda di partecipazione|application form",
    "European Single Procurement Document": r"\bd\.?g\.?u\.?e\b|\bespd\b",
    "Power of attorney": r"\bprocura\b|power of attorney",
    "ANAC payment receipt": r"(?:ricevuta|comprova).{0,24}pagamento.{0,24}anac",
    "Stamp duty payment evidence": r"assolvimento.{0,20}imposta di bollo",
    "Beneficial ownership declaration": r"dichiarazione relativa al titolare effettivo",
    "Conflict of interest declaration": r"dichiarazione di assenza di conflitto",
    "Company ownership declaration": r"dichiarazione sulla composizione societaria",
    "Third-party capacity documents": r"documentazione in caso di avvalimento",
    "Consortium documents": r"documentazione per i soggetti associati",
    "Technical proposal": r"relazione tecnica|offerta tecnica|technical (?:proposal|offer|bid)",
    "Price proposal": r"offerta economica|(?:financial|price|economic) (?:proposal|offer|bid)",
    "Tax return or VAT declaration": r"modello unico|dichiarazione IVA",
    "Auditor declaration": r"dichiarazione resa.{0,90}articolo 47",
    "Private client references": r"attestazioni rilasciate dal committente privato",
    "Financial statements": r"\bbilanci\b|financial statements",
    "Tax certificate": r"tax (?:clearance )?certificate|certificato di regolarità fiscale",
    "Business registration": r"iscrizione nel registro delle imprese|company registration|business registration",
    "Evidence of previous work": r"certificati rilasciati dall.amministrazione|references from previous clients",
}
DOCS = {label: re.compile(pattern, re.I) for label, pattern in DOCS.items()}
NEGATIVE = re.compile(
    r"non (?:è |sono |viene )?(?:previst|richiest|obbligator|necessari)|non si richiede|"
    r"not (?:mandatory|required|necessary)|no .{0,45}(?:required|necessary)|not applicable",
    re.I,
)
CONDITION = re.compile(
    r"\beventual[ei]\b|in caso di|per i soggetti associati|ove (?:previsto|necessario)|"
    r"if (?:applicable|required|relevant)|where applicable|only if|qualora|dal raggruppamento|dal consorzio",
    re.I,
)
OPTIONAL = re.compile(r"facoltativ|optional|voluntary|non vincolante", re.I)
MANDATORY = re.compile(
    r"a pena di (?:esclusione|inammissibilità)|obbligator|deve\b|devono|dovr[àa]|"
    r"è richiesto|è richiesta|pena di irricevibilità|\bmust\b|\brequired\b|mandatory|\bshall\b",
    re.I,
)
CERT = re.compile(r"\b(?:UNI\s+)?(?:EN\s+)?ISO(?:/IEC)?\s*\d{4,5}(?:\s*:\s*\d{4})?\b", re.I)
GUARANTEE = re.compile(
    r"(?:garanzia|cauzione) provvisoria|bid (?:guarantee|security|bond)|tender security", re.I
)
VISIT = re.compile(r"sopralluogo|site (?:visit|inspection)", re.I)
MONEY = re.compile(
    r"(?:€\.?|\bEUR(?:O)?\b)\s*\d+(?:[.,]\d+| \d{3}\b)*|\d+(?:[.,]\d+)*\s*(?:€|EUR(?:O)?\b)", re.I
)
PERCENT = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|per cento|percent\b)", re.I)
PERIOD = re.compile(r"\b\d+\s*(?:\(\w+\)\s*)?(?:mesi|anni|giorni|months?|years?|days?)\b", re.I)
STATUS = {
    "required": "Required",
    "conditional": "Conditional",
    "optional": "Optional",
    "not_required": "Not required",
    "review": "Check applicability",
    "info": "Information",
    "conflict": "Conflicting instructions",
}


def classify(text, default="review"):
    """Decide whether a clause is mandatory, conditional, excluded or unclear."""
    if NEGATIVE.search(text) or re.search(r"no (?:bid (?:bond|security|guarantee)|site visit)\b", text, re.I):
        return "not_required"
    if OPTIONAL.search(text):
        return "optional"
    if CONDITION.search(text):
        return "conditional"
    if MANDATORY.search(text):
        return "required"
    return default


def clauses(lines):
    """Match short clauses on a single page. Never infer a requirement from a heading alone."""
    list_status = None
    list_start = -1
    for i, line in enumerate(lines):
        if re.search(r"\.{4,}|…{2,}|\bQUESTION\b", line):
            list_status = None
            continue
        heading = " ".join(lines[max(0, i - 1) : i + 1])
        if line.endswith(":") and re.search(
            r"seguent[ei] document|following documents|required documents|documents to submit", heading, re.I
        ):
            list_start = i
            list_status = (
                "conditional" if re.search(r"uno (?:o più )?dei|one of", heading, re.I) else classify(heading)
            )
        bullet = bool(re.match(r"^(?:[•▪●–*-]|\d+[.)]|[a-z][.)])\s+", line, re.I))
        if i - list_start > 18 or re.match(r"^\d+\.\d+\.? |^\d+\. [A-Z ]{8}", line):
            list_status = None
        pair = " ".join(lines[i : i + 2])
        # Continue wrapped sentences, stopping before a new list item or section.
        text = line
        for nxt in lines[i + 1 : i + 4]:
            if text.endswith((".", ";", ":")) or re.match(r"^(?:[•▪●–*-]|\w[.)]|\d+[.)])\s+", nxt):
                break
            text += " " + nxt
        text = re.split(r"(?<=[.;])\s+(?=[A-ZÀ-Ü])", text, maxsplit=1)[0][:650]
        lower = line.lower()
        yield from _documents(line, text, lower, list_status, bullet)
        yield from _qualifications(line, text, pair, lower)
        yield from _certificates_and_guarantees(lines, i, line, text, bullet, list_status)
        yield from _duration_and_scoring(lines, i, line, text)
        yield from _submission_and_visits(line, text, lower)


def _documents(line, text, lower, list_status, bullet):
    """Yield the documents that a line asks for, such as the DGUE or the technical offer."""
    matched_doc = False
    if len(line) < 260:
        for title, pattern in DOCS.items():
            if not pattern.search(line):
                continue
            if title == "Auditor declaration" and "controllo contabile" not in text.lower():
                continue
            if title == "Application form" and "imposta di bollo" in lower:
                continue
            direct = re.search(
                r"must (?:provide|submit|include|attach)|shall (?:submit|include)|"
                r"dev[eo](?:no)? (?:allegare|presentare|indicare|contenere)|a pena di esclusione|"
                r"dovrà essere prodott|must be (?:submitted|provided|attached)",
                text,
                re.I,
            )
            if not (
                bullet
                and list_status
                or direct
                or re.search(r"required documents", line, re.I)
                or bullet
                and re.search(r"^\d+\) ", line)
                and title not in ("Technical proposal", "Price proposal")
            ):
                continue
            if re.search(r"punteggio|valutazione|scoring|points|mancata|omessa", line, re.I):
                continue
            state = classify(line, list_status if bullet and list_status else "review")
            if re.search(r"per i soggetti associati|in caso di avvalimento", line, re.I):
                state = "conditional"
            if list_status == "conditional" and bullet and state != "not_required":
                state = "conditional"
            matched_doc = True
            yield "documents", title, state, "", text
    if bullet and list_status and not matched_doc and not GUARANTEE.search(line):
        if re.search(
            r"certificat|dichiarazion|attestazion|modulo|allegato|documentazione|licen[cs]e|proof of|declaration|form|policy",
            line,
            re.I,
        ):
            yield "documents", "Additional document", classify(line, list_status), "", text


def _qualifications(line, text, pair, lower):
    """Yield turnover, experience and registrations that a line asks for."""
    if re.search(
        r"fatturato (?:globale|minimo|specifico)|(?:annual |minimum )?turnover|minimum revenue", line, re.I
    ):
        if not re.search(r"\bQUESTION\b|comprova|dichiarato", pair, re.I):
            amount = MONEY.search(text)
            if amount or MANDATORY.search(text) or NEGATIVE.search(text):
                yield "financial", "Turnover", classify(text), amount[0] if amount else "", text
    if re.search(
        r"requisiti di idoneità tecnico professionale|technical qualifications? (?:are )?required", line, re.I
    ):
        yield "technical", "Professional qualifications", classify(text), "", text
    if re.search(
        r"iscrizione in un registro (?:professionale|commerciale)|iscritt[oa] nel registro delle imprese",
        line,
        re.I,
    ):
        yield "technical", "Check registration declaration", "review", "", text
    if re.search(
        r"aver (?:eseguito|svolto)|esecuzione negli ultimi|previous experience|years? (?:of )?(?:relevant )?experience|"
        r"similar (?:contracts|projects)|iscrizione nel registro delle imprese",
        line,
        re.I,
    ):
        if not re.search(r"calcoli di propria|capitale sociale|p\.iva", text, re.I):
            title = "Business registration" if "iscrizione" in lower else "Previous experience"
            amount = MONEY.search(text)
            yield "technical", title, classify(text), amount[0] if amount else "", text


def _certificates_and_guarantees(lines, i, line, text, bullet, list_status):
    """Yield certificates and the bid guarantee, with their figures."""
    for cert in CERT.finditer(line):
        nearby = " ".join(lines[max(0, i - 2) : i + 1])
        if not re.search(
            r"certific|accredit|posses|must hold|obbligatori|requir|riduzion|compliant|optional|facoltativ",
            nearby,
            re.I,
        ):
            continue
        if re.search(r"organismi accreditati|standard di identità", nearby, re.I):
            continue
        state = classify(text)
        if state != "not_required" and re.search(r"riduzion|reduction|bonus|punteggio", nearby, re.I):
            state = "conditional"
        yield "certifications", cert[0].upper(), state, "", text
    if GUARANTEE.search(line) and not re.search(
        r"riduzione|svincol|incamer|restituzion|errone|mancat|sanabil", line, re.I
    ):
        rate, amount = PERCENT.search(text), MONEY.search(text)
        state = classify(text)
        if rate or amount or state != "review" or (bullet and list_status):
            figures = " · ".join(m[0] for m in (rate, amount) if m)
            yield "guarantee", "Bid guarantee", state, figures, text


def _duration_and_scoring(lines, i, line, text):
    """Yield how long the contract lasts and how the offers are scored."""
    if re.search(
        r"durata (?:del contratto|dell.appalto|della fornitura|del servizio)|contract (?:term|duration)|"
        r"(?:^|riepilogo )durata\s*[:–-]?\s*\d+|contract (?:will last|runs for)|"
        r"(?:contratto|appalto|accordo quadro) (?:ha|avrà) (?:la |una )?durata di",
        line,
        re.I,
    ):
        period = PERIOD.search(text)
        if period and not re.search(r"proroga|rinnov|extension|renewal", text, re.I):
            yield "duration", "Duration", "info", period[0].lower(), text[: period.end()]
        elif re.search(r"decorre dal|starts on", text, re.I):
            yield "duration", "Contract dates", "info", "", text
    score = re.match(
        r"^(offerta tecnica|offerta economica|technical(?: offer| proposal| quality)?|price(?: offer)?|quality)"
        r"\s*[:–-]?\s*(\d{1,3}(?:[.,]\d+)?)\s*(%|points?|punti)?$",
        line,
        re.I,
    )
    if score and (
        score[3] or re.search(r"punteggio|maximum points|weighting", " ".join(lines[max(i - 6, 0) : i]), re.I)
    ):
        title = "Price" if re.search(r"economica|price", score[1], re.I) else "Technical quality"
        yield "evaluation", title, "info", score[2] + ("%" if score[3] == "%" else " points"), line
    elif re.search(r"criterio (?:del|di aggiudicazione)|award criterion", line, re.I) and re.search(
        r"qualità.prezzo|minor prezzo|lowest price|most economically advantageous", text, re.I
    ):
        method = (
            "Lowest price" if re.search(r"minor prezzo|lowest price", text, re.I) else "Quality and price"
        )
        yield "evaluation", "Award method", "info", method, text


def _submission_and_visits(line, text, lower):
    """Yield how to send the offer, and if a visit to the site is needed."""
    if (
        re.search(r"offert[ae]|bids?|proposals?|submi(?:t|ssion)", line, re.I)
        and re.search(r"presentat[ae]|inviare|pervenire|submit|submission", text, re.I)
        and re.search(
            r"\bPAD\b|piattaforma|telematic|portal|electronic|by post|by email|in person", text, re.I
        )
    ):
        if not re.search(
            r"chiariment|questions|apertura|opening|non (?:sono|saranno) considerate|si consiglia|ritirare|sostituiscono",
            text,
            re.I,
        ):
            yield "submission", "Submission channel", classify(text), "", text
    if re.search(r"se configurato|se previsto|if enabled|richieste di sopralluogo", text, re.I):
        return
    if VISIT.search(line) and not re.fullmatch(r"(?:\d+\.? )?(?:sopralluogo|site visit)", lower):
        # A mandatory booking procedure does not make a voluntary visit mandatory.
        if re.search(
            r"richiesta (?:di|per effettuare) sopralluogo|ciascun incaricato|delega conferita|"
            r"booking|request for a site visit|segnalate e gestite|specifica richiesta",
            text,
            re.I,
        ):
            return
        state = classify(text)
        if state == "required" and not re.search(
            r"obbligatori[oa]\b|obbligo di sopralluogo|pena di esclusione|sopralluogo (?:è |deve |dovrà )"
            r"|mandatory|required|must (?:attend|visit|undertake|conduct|carry out)",
            text,
            re.I,
        ):
            state = "review"
        if state != "review" or re.search(r"prenot|obbligo|visit the site|book", text, re.I):
            yield "visit", "Site visit", state, "", text


def build_checklist(documents):
    """Combine bid requirements across documents while retaining their sources."""
    groups = {key: [] for key in TOPICS}
    seen = set()
    for doc in documents:
        for page in doc["pages"]:
            lines = [" ".join(line.split()) for line in page["text"].splitlines() if line.strip()]
            page_text = " ".join(lines)
            for key, title, status, detail, evidence in clauses(lines):
                if not evidence or evidence not in page_text:
                    raise ValueError(f"Checklist passage missing from {doc['path']} page {page['number']}")
                if page["review"] or page["method"].endswith("ocr") or doc["path"].lower().endswith(".xml"):
                    status = "review"
                token = (key, title, status, detail, evidence.casefold())
                if token in seen:
                    continue
                seen.add(token)
                groups[key].append(
                    dict(
                        title=title,
                        status=status,
                        detail=detail,
                        evidence=evidence,
                        source=doc["path"],
                        page=page["number"],
                        method=page["method"],
                    )
                )
    for key, entries in groups.items():
        for title in {item["title"] for item in entries}:
            same = [item for item in entries if item["title"] == title]
            states = {item["status"] for item in same}
            if (
                title != "Additional document"
                and "required" in states
                and states.intersection({"not_required", "optional"})
            ):
                for item in same:
                    item["conflict"] = True
            if key in ("duration", "evaluation") and len({item["detail"] for item in same}) > 1:
                for item in same:
                    item["conflict"] = True
        entries.sort(key=lambda x: (not x.get("conflict"), not x["detail"], x["status"] == "review"))
    return groups


def render_checklist(report, destination):
    """Format the checklist as Markdown for a reviewer."""

    def link(item):
        path = quote(os.path.relpath(item["source"], destination.parent))
        return f"[{Path(item['source']).name}, p. {item['page']}]({path}#page={item['page']})"

    name = report.get("tender_id") or (
        Path(report["documents"][0]["path"]).stem if report["documents"] else "No readable documents"
    )
    lines = [
        f"# Bidding checklist — {name}",
        "",
        "Draft for review. Check the applicable lot and latest buyer instructions before bidding.",
        "Check boxes mark tasks to complete or verify. Source passages are in the original language.",
        "",
    ]
    if not any(report["checklist"].values()):
        lines.append("No checklist clauses identified. Check that the buyer instructions were included.")
    for warning in report["warnings"]:
        if "could not be read" in warning or "OCR failed" in warning:
            lines.append(f"- File warning — {warning}")
    for key, title in (("deadline", "Submission deadline"), ("contract_value", "Contract value")):
        lines.extend([f"## {title}", ""])
        check = report["verification"][key]
        lines.append(" ".join(check["reasons"]))
        if key == "deadline" and report["ted_deadline_dates"]:
            lines.append("- Official notice — " + ", ".join(report["ted_deadline_dates"]))
        if key == "deadline":
            for change in report["deadline_changes"]["changes"]:
                before = f" (before: {change['previous']})" if change["previous"] else ""
                lines.append(
                    f"- [ ] Changed by a later notice — **{change['value']}**{before} · {link(change)}"
                )
            for pause in report["deadline_changes"]["suspensions"]:
                when = f" on {pause['issued']}" if pause["issued"] else ""
                lines.append(f"- [ ] Suspension notice{when} · {link(pause)}")
        shown = set()
        for item in report["fields"][key]:
            label = item.get("basis", "Document")
            token = label, re.sub(r"€|EUR(?:O)?|\s", "", item["value"], flags=re.I)
            if token in shown or (label == "possible related amount" and shown):
                continue
            shown.add(token)
            lines.append(f"- {label.capitalize()} — **{item['value']}** · {link(item)}")
        lines.append("")
    for key, label in TOPICS.items():
        lines.extend([f"## {label}", ""])
        if key == "guarantee" and any(
            "%" in m["detail"] and MONEY.search(m["detail"]) for m in report["checklist"][key]
        ):
            lines.extend(
                [
                    "Check the calculation basis with the buyer. The figures below are quoted from the document.",
                    "",
                ]
            )
        items = report["checklist"][key]
        if not items:
            lines.append("No clear passage found. Check the original instructions.")
        shown = set()
        for item in items:
            status = item["status"]
            if (
                status == "review"
                and not item["detail"]
                and item["title"] != "Additional document"
                and any(other["title"] == item["title"] and other["status"] != "review" for other in items)
            ):
                if key in ("visit", "guarantee", "submission", "documents"):
                    continue
            distinct = key in ("technical", "financial") or item["title"] == "Additional document"
            token = (item["title"], status, item["detail"], item["evidence"] if distinct else "")
            if token in shown:
                continue
            shown.add(token)
            mark = "- " if status in ("not_required", "optional", "info") else "- [ ] "
            display = item["detail"]
            if key == "duration":
                for local, english in [("mesi", "months"), ("giorni", "days"), ("anni", "years")]:
                    display = display.replace(local, english)
            detail = " — " + display if display else ""
            note = STATUS[status]
            if item.get("conflict"):
                note = STATUS["conflict"] + " · " + note
                mark = "- [ ] Check "
            evidence = item["evidence"].replace("<", "&lt;").replace(">", "&gt;")
            lines.extend(
                [f"{mark}**{item['title']}{detail}** · {note} · {link(item)}", f"  > {evidence}", ""]
            )
        lines.append("")
    lines.append(
        "The JSON report includes additional matching passages. A missing match does not waive a requirement."
    )
    return "\n".join(lines) + "\n"
