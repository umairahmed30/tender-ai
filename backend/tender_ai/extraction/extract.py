"""Extract tender facts and their original passages from local files."""

import argparse
import json
import re
import sqlite3
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile

from tender_ai.collector.start_pages import notice_context
from tender_ai.core.config import EXTRACTIONS_DIR
from tender_ai.database.connection import database
from tender_ai.database.notices import buyer_files, describe_history, latest_deadlines, saved_history
from tender_ai.documents.document_text import ERRORS, extract_pages
from tender_ai.extraction.checklist import build_checklist, render_checklist
from tender_ai.extraction.deadlines import DATE, deadline_hint, deadline_summary, normalize_date, notice_dates
from tender_ai.extraction.extensions import deadline_changes, describe
from tender_ai.extraction.tables import cpv_codes, table_total
from tender_ai.extraction.verification import LABELS, STATUS, verify_fields

FIELDS = ("deadline", "contract_value", "cpv", "eligibility", "penalties")
DEADLINE = re.compile(
    r"fine periodo per il caricamento|(?:termine|scadenza|entro).{0,80}offert[ae]"
    r"|offert[ae].{0,90}\bentro|offert[ae] dev(?:e|ono) pervenire|(?:submission|bid|tender|offer) deadline"
    r"|deadline for (?:the )?(?:submission|receipt|bids|tenders|offers)"
    r"|(?:bids|tenders|offers) (?:must be (?:submitted|received)|due)",
    re.I,
)
VALUE = re.compile(
    r"importo massimo di(?= (?:€|eur))|(?:a|della) base d['’]asta|valore complessivo dell['’]appalto|importo (?:complessivo|stimato|a base (?:di|della) gara)|valore (?:globale |complessivo )?stimato"
    r"|(?:estimated |total )?(?:contract|tender) value|estimated (?:total )?value",
    re.I,
)
NUMBER = r"\d+(?:[.,'’]\d+| \d{3}\b)*"
MONEY = re.compile(rf"(?:€|\bEUR(?:O)?\b)\s*{NUMBER}|{NUMBER}\s*(?:€|EUR(?:O)?\b)", re.I)
ELIGIBILITY = re.compile(
    r"fatturato (?:globale|minimo|specifico)|iscrizione (?:nel|al) registro"
    r"|iscritt[oa] (?:nel|al) registro delle imprese|iscrizione in un registro commerciale"
    r"|requisiti di idoneità (?:tecnico )?professionale|aver (?:eseguito|svolto)|minimum (?:annual )?turnover|must (?:have|hold|be registered)"
    r"|eligibility (?:criteria|requirements)",
    re.I,
)
PENALTY = re.compile(r"\b(?:penale|penali|penalità|penalt(?:y|ies)|liquidated damages)\b", re.I)


# Legal citations, opening dates and filing stamps often sit next to bid instructions.
OTHER_DATE = re.compile(
    r"chiariment|clarification|question|apertura|opening|seduta|sessione di gara|pubblicazion|pubblicato in data"
    r"|invoice|fattura|explanations|decreto|gazzetta|regolamento|legge|d\.p\.r\.|d\.l(?:gs)?\.|contract starts"
    r"|prot\. n\.|periodo minimo durante|ai sensi dell.art|delitti|CAM Edilizia",
    re.I,
)


NOT_PRICE = re.compile(
    r"garanzi|fatturato|cauzione|turnover|deposit|penal|interferenz|manodopera|opzione|presunto|costi|sicurezza"
    r"|%|per cento|almeno|non inferiore|minimum|requisiti|servizi analoghi|annuo|imposta di bollo|pari o superiore|prezzo unitario|unit price"
    r"|aver eseguito|soglia comunitaria|qualificazione|fatturat[oi]|service fee",
    re.I,
)
# The whole value with its options, as asked by art. 14 of the Code, often spread over several lines.
WHOLE_MAXIMUM = re.compile(
    r"(?:importo|valore)\s+(?:complessivo|globale)\s+(?:massimo|stimato)[^.;€]{0,40}(?:\(?comprensiv[oa][^€;]{0,40}\)?)?"
    r"[^€;]{0,120}?(?:ammonta\s+a|è\s+pari\s+a[d]?|è\s+di)\s*$",
    re.I,
)
WHOLE_START = re.compile(r"(?:importo|valore)\s+(?:complessivo|globale)\s+(?:massimo|stimato)", re.I)
NOT_WHOLE = re.compile(r"\blott[oi]\b|garanzi|fatturato|servizi analoghi|annuo|manodopera", re.I)
RATE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|‰|per mille|per cento|per cent)", re.I)
CRIMINAL = re.compile(
    r"codice penale|decreto penale|condann[ae] penal|responsabilità penal|sanzioni penal|criminal", re.I
)


def amount_key(value):
    """Compare differently formatted euro amounts without changing source strings."""
    number = re.sub(r"[^\d.,]", "", value)
    parts = re.split(r"[.,]", number)
    if len(parts) > 1 and len(parts[-1]) in (1, 2):
        number = "".join(parts[:-1]) + "." + parts[-1]
    else:
        number = "".join(parts)
    try:
        return Decimal(number)
    except InvalidOperation:
        return value


# Restrict OCR spelling tolerance to known labels. Keep the cited text and digits intact.
OCR_TURNOVER = re.compile(r"\bfatturato\s+(?:g[i1l]oba[i1l]e|minim[o0]|spec[i1l]fico)\b", re.I)


def candidates(page):
    """Yield the field name, value and supporting passage for each rule match."""
    rows = [s.expandtabs() for s in page.text.splitlines() if s.strip()]
    lines = [" ".join(row.split()) for row in rows]
    for i, line in enumerate(lines):
        context = " ".join(lines[i : i + 3])
        # Stop at the first date so a nearby row cannot lend its deadline.
        pair = " ".join(lines[i : i + 2])
        # Tables often put the date and time in separate cells on consecutive lines.
        if DEADLINE.search(line) and not DATE.search(line) and i + 2 < len(lines):
            if re.fullmatch(r"(?:data|date|giorno)[: ]*", lines[i + 1], re.I) and DATE.match(lines[i + 2]):
                pair = context
            elif DATE.fullmatch(lines[i + 1]) and re.fullmatch(
                r"(?:ore|time|at)?[ :]*[0-2]?\d *[:.] *[0-5]\d", lines[i + 2], re.I
            ):
                pair = context
        match = DATE.search(pair)
        if match and (match.start() < len(line) or not DEADLINE.search(pair[len(line) : match.start()])):
            label = pair[: match.start()]
            if DEADLINE.search(label) and not OTHER_DATE.search(label):
                value = normalize_date(match, label)
                if value:
                    yield "deadline", value, pair[: match.end()]
        total = table_total(lines, i)
        if total and not NOT_PRICE.search(line):
            yield "contract_value", total, line
        for label in VALUE.finditer(line):
            if total:
                # The next line may contain a different row's price.
                break
            tail = pair[label.end() :]
            amount = MONEY.search(tail)
            if not amount or amount.start() >= 115:
                continue
            prefix = pair[: label.end() + amount.start()]
            if NOT_PRICE.search(prefix) or MONEY.search(prefix[label.start() :]):
                continue
            if "importo massimo di" in label[0].lower() and not re.search(
                r"accordo quadro|appalto|contratto", pair, re.I
            ):
                continue
            start = label.start() if MONEY.search(line[: label.start()]) else 0
            excerpt = pair[start : label.end() + amount.end()]
            # A repeat-services option may have its own estimate on a wrapped line.
            if re.search(r"importo stimato.{0,40}non superiore", excerpt, re.I):
                prior = " ".join(lines[max(0, i - 5) : i])
                if re.search(r"ripetizione del servizio|facoltà di affidare", prior, re.I):
                    excerpt = prior + " " + excerpt
            yield "contract_value", amount[0], excerpt
            total = amount[0]
        # The label above reads two lines. The full wording of the whole value can need three.
        start = None if total else WHOLE_START.search(line)
        if start:
            passage = context[start.start() :]
            amount = MONEY.search(passage)
            if amount and WHOLE_MAXIMUM.match(passage[: amount.start()]) and not NOT_WHOLE.search(passage):
                yield "contract_value", amount[0], passage[: amount.end()]
        for code in cpv_codes(rows, i, page.method.endswith("ocr")):
            yield "cpv", code, line
        turnover = page.method.endswith("ocr") and OCR_TURNOVER.search(line)
        if (
            (ELIGIBILITY.search(line) or turnover)
            and not re.search(r"\.{4,}\s*\d+\s*$|p\.iva|n\. r\.e\.a|calcoli di propria", line, re.I)
            and not re.search(
                r"\bQUESTION\b|calcoli di propria convenienza|capitale sociale deliberato", context
            )
        ):
            # Wrapped experience clauses can span several rows in a table.
            clause = (
                " ".join(lines[i : i + 6]) if re.search(r"aver (?:eseguito|svolto)", line, re.I) else context
            )
            yield "eligibility", clause[:600], clause[:600]
        if PENALTY.search(line) and not CRIMINAL.search(line):
            clause = " ".join(lines[i : i + 4])[:550]
            if RATE.search(clause) or MONEY.search(clause):
                yield "penalties", clause, clause


def semantic_windows(documents, missing):
    """Only send short, source-backed passages to the local sentence encoder."""
    for doc in documents:
        for page in doc["pages"]:
            if page["review"]:
                continue
            lines = [" ".join(s.split()) for s in page["text"].splitlines() if s.strip()]
            for i, line in enumerate(lines):
                for text in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ü])", line):
                    dates = list(DATE.finditer(text))
                    amounts = list(MONEY.finditer(text))
                    if len(text) > 500:
                        continue
                    if len(dates) == 1 or len(amounts) == 1:
                        bare = MONEY.sub("", DATE.sub("", text))
                        if i and sum(c.isalpha() for c in bare) < 6:
                            previous = lines[i - 1]
                            if not DATE.search(previous) and not MONEY.search(previous):
                                text = previous[-220:] + " " + text
                    if dates and i >= 2 and len(text) < 70 and not DATE.search(lines[i - 2]):
                        if text.startswith(lines[i - 1]) and len(lines[i - 1]) < 35:
                            text = lines[i - 2][-160:] + " " + text
                    if dates and text.lower().endswith("ore") and i + 1 < len(lines):
                        clock = re.match(r"^\d{1,2}[:.]\d{2}\b", lines[i + 1])
                        if clock:
                            text += " " + clock[0]
                    values = {}
                    if (
                        len(dates) == 1
                        and re.search(
                            r"offert[ae]\b|propost|domand|plic[ho]|candidat|ricevimento|presentazione|consegn|pervenire|"
                            r"\bbids?\b|proposals?|applications?|submissions?|tenders?|offers?|quotations?",
                            text,
                            re.I,
                        )
                        and not OTHER_DATE.search(text)
                        and re.search(
                            r"entro|termine|scadenza|consegn|ricezione|pervenire|invi[oa]|before|until|close|by |due|reach|deadline|no later",
                            text,
                            re.I,
                        )
                    ):
                        match = DATE.search(text)
                        value = normalize_date(match, text[: match.start()])
                        if value:
                            values["deadline"] = value
                    if (
                        "contract_value" in missing
                        and len(amounts) == 1
                        and not NOT_PRICE.search(text)
                        and re.search(
                            r"appalto|contratt|servizio|importo|budget|project|contract|procurement|allocated|tender",
                            text,
                            re.I,
                        )
                        and not re.search(
                            r"cost[io] |sicurezza|manodopera|interferenz|deposit|garanzia|turnover|fatturato|penal|security|fee|%",
                            text,
                            re.I,
                        )
                    ):
                        values["contract_value"] = amounts[0][0]
                    if (
                        "eligibility" in missing
                        and not re.search(
                            r"garanzia|certificazioni che danno|se applicabile|fvoe|risulta carente|QUESTION|dichiarazione sostitutiva",
                            text,
                            re.I,
                        )
                        and re.search(
                            r"esperienz|qualific|requisit|certific|ammess|operatori|iscritt|possesso|partecipare|"
                            r"eligible|experience|licen[cs]|applicants|bidders|revenue|registered|accredit",
                            text,
                            re.I,
                        )
                    ):
                        values["eligibility"] = text
                    if (
                        "penalties" in missing
                        and not re.search(
                            r"condanna|reato|codice penale|delitti|criminal|sanzione amministrativa",
                            text,
                            re.I,
                        )
                        and re.search(
                            r"[€%‰]|per mille|euro|per cent|daily|giornalier|per ogni giorno|per day",
                            text,
                            re.I,
                        )
                        and re.search(
                            r"ritard|sanzion|inademp|penal|delay|late delivery|deduct|fine\b|damages",
                            text,
                            re.I,
                        )
                    ):
                        values["penalties"] = text
                    if values:
                        masked = MONEY.sub("AMOUNT", DATE.sub("DATE", text))
                        masked = re.sub(r"^[IVX]+(?:\.\d+)+[.)]?\s+", "", masked)
                        yield masked.strip(" .:;-"), values, text, doc["path"], page


def ai_suggestions(documents, fields):
    """Use similar passages to add possible matches for human review."""
    from tender_ai.ai.semantic import encoder
    from tender_ai.ai.setup_ai import MODEL, REVISION

    missing = {k for k in ("eligibility", "contract_value", "penalties") if not fields[k]}
    windows = list(semantic_windows(documents, missing))
    texts = list(dict.fromkeys(w[0] for w in windows))
    predictions = dict(zip(texts, encoder().classify(texts), strict=True))
    suggestions = {}
    for masked, values, text, path, page in windows:
        key, score, margin = predictions[masked]
        if key not in values or score < 0.59 or margin < 0.05:
            continue
        value = values[key]
        if any(
            m["value"] == value or (key == "deadline" and m["value"].startswith(value)) for m in fields[key]
        ):
            continue
        # Include the rest of a wrapped clause so percentages retain their conditions.
        if key in ("penalties", "eligibility") and not text.endswith((".", ";", "!")):
            normalized = " ".join(page["text"].split())
            start = normalized.find(text)
            if start >= 0:
                tail = normalized[start + len(text) : start + len(text) + 300]
                ending = re.search(r"[.;](?:\s|$)", tail)
                if ending:
                    value = text = text + tail[: ending.start() + 1]
        entry = dict(
            value=value,
            source=path,
            page=page["number"],
            evidence=text,
            method=page["method"],
            ocr_confidence=page["confidence"],
            review=True,
            extractor="semantic",
            similarity=score,
        )
        suggestions.setdefault(key, []).append(entry)
    count = 0
    for key, matches in suggestions.items():
        seen = set()
        for entry in sorted(matches, key=lambda m: -m["similarity"]):
            if entry["value"] in seen:
                continue
            fields[key].append(entry)
            seen.add(entry["value"])
            count += 1
            if key != "deadline" and len(seen) == 3:
                break
    return dict(status="active", model=MODEL, revision=REVISION, passages=len(texts), suggestions=count)


def _read_documents(paths, page_reader):
    """Keep source pages and warnings so a reviewer can verify every match."""
    fields = {key: [] for key in FIELDS}
    documents, warnings = [], []
    for path in paths:
        try:
            pages = page_reader(path)
        except ERRORS as exc:
            warnings.append(f"{path} could not be read. {exc}")
            continue
        documents.append({"path": str(path), "pages": [asdict(p) for p in pages]})
        for page in pages:
            if page.review:
                warnings.append(f"{path} p. {page.number} — {page.review}")
            for key, value, evidence in candidates(page):
                entry = dict(
                    extractor="rules",
                    value=value,
                    source=str(path),
                    page=page.number,
                    evidence=evidence,
                    method=page.method,
                    ocr_confidence=page.confidence,
                    review=bool(
                        page.review or page.method.endswith("ocr") or key in ("eligibility", "penalties")
                    ),
                )
                if entry not in fields[key]:
                    fields[key].append(entry)
    return documents, fields, warnings


def _rank_amounts(fields):
    # Prefer explicitly labelled estimates over background project budgets.
    for item in fields["contract_value"]:
        label = item["evidence"].lower()
        if re.search(r"ripetizione del servizio|facoltà di affidare", label):
            item["basis"] = "optional services"
            item["review"] = True
        elif "importo massimo di" in label:
            item["basis"] = "maximum amount"
        elif "a base" in label or "della base" in label:
            item["basis"] = "base amount"
        elif any(
            x in label
            for x in (
                "valore globale stimato",
                "estimated total value",
                "valore stimato complessivo",
                "valore complessivo dell",
                "importo complessivo massimo",
                "importo globale massimo",
            )
        ):
            item["basis"] = "overall estimate"
        elif re.search(
            r"importo stimato|complessivo stimato|valore (?:globale |complessivo )?stimato|value", label
        ):
            item["basis"] = "estimate"
        elif re.search(r"complessivo (?:del contratto|dell['’]appalto)", label):
            item["basis"] = "contract total"
        else:
            item["basis"] = "possible related amount"
            item["review"] = True
    order = [
        "overall estimate",
        "estimate",
        "maximum amount",
        "contract total",
        "base amount",
        "optional services",
        "possible related amount",
    ]
    fields["contract_value"].sort(key=lambda x: order.index(x["basis"]))


def _rank_clauses(fields):
    # Surface specific clauses ahead of table-of-contents entries and general references.
    fields["penalties"].sort(
        key=lambda x: (
            bool(
                re.search(
                    r"irrogazione di penali|ammontare (?:delle|complessivo)|sanzioni di cui sopra",
                    x["value"],
                    re.I,
                )
            ),
            not re.search(r"ritard|delay|per ogni giorno|per day|giornalier", x["value"], re.I),
            not RATE.search(x["value"]),
        )
    )
    fields["eligibility"].sort(
        key=lambda x: (
            x["source"].lower().endswith(".xml"),
            "aggregazione di imprese" in x["value"].lower(),
            not MONEY.search(x["value"]),
            not re.search(r"fatturato|aver eseguito|iscrizione|turnover", x["value"], re.I),
        )
    )


def _review_fields(fields, ted_dates, documents, warnings):
    """Flag missing evidence, conflicting dates and competing contract values."""
    summary = deadline_summary(fields["deadline"], ted_dates, documents)
    if summary["status"] in ("missing", "ted_only"):
        warnings.append(deadline_hint(summary))
        if summary["status"] == "ted_only":
            warnings.append(
                "Only the date of the notice is available. Confirm the date and time with the buyer."
            )
    elif summary["status"] == "review":
        warnings.append("Check the submission dates against the latest buyer instructions.")
    elif not any(len(v) > 10 for v in summary["document_values"]):
        warnings.append("Submission time missing. Confirm the cutoff with the buyer.")
    if summary["review"]:
        for item in fields["deadline"]:
            item["review"] = True
    for key, results in fields.items():
        if not results and key != "deadline":
            warnings.append(f"No {key} found in the documents")
    amounts = fields["contract_value"]
    values = {
        amount_key(entry["value"]) for entry in amounts if entry.get("basis") != "possible related amount"
    }
    if not values and amounts:
        warnings.append("Only possible related amounts found. Verify the contract value.")
    if len(values) > 1:
        warnings.append("Several amounts found. Verify which applies to your bid.")
        for entry in amounts:
            entry["review"] = True
    verification = verify_fields(fields, documents, summary, len(values) > 1)
    return summary, verification


def extract(paths, ted_dates=(), *, ai=False, page_reader=extract_pages):
    """Build a report for one tender. A custom page reader can reuse cached OCR."""
    documents, fields, warnings = _read_documents(paths, page_reader)
    ai_info = {"status": "disabled"}
    if ai:
        try:
            ai_info = ai_suggestions(documents, fields)
        except Exception as exc:
            # The optional runtime uses native exceptions for missing or invalid weights.
            ai_info = {"status": "unavailable"}
            warnings.append(
                f"AI unavailable ({type(exc).__name__}). Rules only. See docs/extraction.md for setup."
            )
    _rank_amounts(fields)
    _rank_clauses(fields)
    summary, verification = _review_fields(fields, ted_dates, documents, warnings)
    changes = deadline_changes(documents, fields["deadline"])
    if changes["status"] != "none":
        warnings.insert(0, describe(changes))
        if verification["deadline"]["status"] != "missing":
            verification["deadline"]["status"] = "review"
            for item in fields["deadline"]:
                item["review"] = True
        verification["deadline"]["reasons"].insert(0, describe(changes))
    return dict(
        ai=ai_info,
        fields=fields,
        checklist=build_checklist(documents),
        verification=verification,
        deadline_summary=summary,
        deadline_changes=changes,
        ted_deadline_dates=summary["ted_dates"],
        warnings=warnings,
        documents=documents,
    )


def tender_files(tender_id):
    """Look up saved document paths and the original TED dates for one notice."""
    with database(read_only=True) as db:
        row = db.execute(
            "SELECT local_paths, raw_path FROM tenders WHERE tender_id = ?", (tender_id,)
        ).fetchone()
        latest = latest_deadlines(db).get(tender_id)
    if not row:
        raise ValueError("Unknown tender ID")
    notice = notice_context(row[1], tender_id)
    dates = notice.get("deadline-receipt-tender-date-lot") or []
    if isinstance(dates, str):
        dates = [dates]
    paths = json.loads(row[0] or "[]")
    # The summary would only repeat the notice when buyer files are available.
    return [Path(p) for p in buyer_files(paths) or paths], notice_dates(latest or dates)


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*")
    parser.add_argument("--tender-id")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--ai",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Use local semantic matching (default on). Use --no-ai for rules only.",
    )
    args = parser.parse_args()
    if bool(args.files) == bool(args.tender_id):
        parser.error("Supply files or --tender-id")
    try:
        paths, dates = tender_files(args.tender_id) if args.tender_id else (args.files, [])
    except (sqlite3.Error, OSError, ValueError) as exc:
        parser.error(str(exc))
    if not paths:
        parser.error("No saved files for this tender")
    name = args.tender_id or paths[0].stem
    output = args.output or EXTRACTIONS_DIR / (Path(name).name + ".json")
    if output.suffix.lower() != ".json" or output.resolve() in {p.resolve() for p in paths}:
        parser.error("Choose a separate JSON output file")
    checklist_file = output.with_suffix(".checklist.md")
    if checklist_file.exists() and re.search(r"(?im)^- \[x\]", checklist_file.read_text()):
        parser.error(
            "The existing checklist has checked tasks. Use --output with a new JSON filename to keep your progress."
        )
    if checklist_file.resolve() in {p.resolve() for p in paths}:
        parser.error("Choose a different output name to avoid replacing an input file")
    report = extract(paths, dates, ai=args.ai)
    report["tender_id"] = args.tender_id
    report["ted_history"] = []
    if args.tender_id:
        with database(read_only=True) as db:
            report["ted_history"] = saved_history(db, args.tender_id)
        if not buyer_files(map(str, paths)):
            report["warnings"].insert(0, "Only the public notice was read. Get the buyer's documents.")
        if moved := describe_history(report["ted_history"]):
            report["warnings"].insert(0, moved)
            report["verification"]["deadline"]["reasons"].insert(0, moved)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=output.parent, encoding="utf-8", delete=False) as tmp:
        json.dump(report, tmp, ensure_ascii=False, indent=2)
    Path(tmp.name).replace(output)
    pages = [p for doc in report["documents"] for p in doc["pages"]]
    print(
        f"Read {len(report['documents'])}/{len(paths)} files, {len(pages)} pages, "
        f"{sum(p['method'].endswith('ocr') for p in pages)} using OCR."
    )
    ai_info = report["ai"]
    if ai_info["status"] == "active":
        print(
            f"Local AI checked {ai_info['passages']} passages and added {ai_info['suggestions']} suggestions for review."
        )
    else:
        print(f"Local AI {ai_info['status']}. Using rules only.")
    for key, check in report["verification"].items():
        print(f"{LABELS[key]} — {STATUS[check['status']]}. {' '.join(check['reasons'])}")
    if report["deadline_changes"]["status"] != "none":
        print("IMPORTANT —", describe(report["deadline_changes"]))
        for change in report["deadline_changes"]["changes"]:
            print(f"  {change['value']} — {Path(change['source']).name}, p. {change['page']}")
    if moved := describe_history(report["ted_history"]):
        print("OFFICIAL —", moved)
    print("Source examples")
    summary = report["deadline_summary"]
    if summary["status"] == "ted_only":
        print(
            "Deadline from the notice only [review] —",
            ", ".join(summary["ted_dates"]),
            "(time unknown)",
        )
    if ref := summary.get("referral"):
        print(f"{deadline_hint(summary)} ({Path(ref['source']).name}, p. {ref['page']})")
    if summary["status"] == "review" and len(summary["document_values"]) > 1:
        print("Different submission deadlines found. Check both sources before bidding.")
        for item in report["fields"]["deadline"]:
            prefix = "[AI review] " if item["extractor"] == "semantic" else ""
            print(f"  {prefix}{item['value']} — {Path(item['source']).name}, p. {item['page']}")
    amounts = report["fields"]["contract_value"]
    if len({amount_key(x["value"]) for x in amounts if x["basis"] != "possible related amount"}) > 1:
        for label, value in dict.fromkeys(
            (x["basis"], x["value"]) for x in amounts if x["basis"] != "possible related amount"
        ):
            print(f"  {label} — {value}")
    for key, matches in report["fields"].items():
        if key == "deadline" and summary["status"] == "review" and len(summary["document_values"]) > 1:
            continue
        if matches:
            first = max(matches, key=lambda m: len(m["value"])) if key == "deadline" else matches[0]
            if key == "contract_value":
                key += f" ({first['basis']})"
            mark = " [review]" if first["review"] else ""
            if first["extractor"] == "semantic":
                mark = " [AI review]"
            preview = first["value"] if first["extractor"] == "semantic" else first["value"][:250]
            print(f"{key}{mark} — {preview} ({Path(first['source']).name}, p. {first['page']})")
    if dates and summary["status"] != "ted_only":
        print("TED deadline dates —", ", ".join(report["ted_deadline_dates"]))
    for warning in report["warnings"][:10]:
        if not summary.get("referral") or warning != deadline_hint(summary):
            print("Review —", warning)
    if pages:
        draft = render_checklist(report, checklist_file)
        with NamedTemporaryFile("w", dir=output.parent, encoding="utf-8", delete=False) as tmp:
            tmp.write(draft)
        Path(tmp.name).replace(checklist_file)
        print("Bidding checklist in", checklist_file)
    print("Full results and all warnings in", output)
    if not any(p["text"].strip() for p in pages):
        raise SystemExit(1)
