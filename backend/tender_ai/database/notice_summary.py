"""Write a short readable file for tenders without buyer files.

The file is a summary of the public notice, which search and extraction can cite. It
does not replace the buyer's documents and is removed once those arrive.
"""

import json

from tender_ai.collector.notice_pdf import safe_folder
from tender_ai.core.config import DOCS_DIR
from tender_ai.database.notices import ANAC_FILE, TED_FILE, buyer_files, deadlines, durations, values


def unique(field):
    return list(dict.fromkeys(values(field)))


def euro(value):
    """Write an amount the Italian way: 1234.5 becomes "€ 1.234,50"."""
    try:
        text = f"{float(value):,.2f}"
    except ValueError:
        return value
    return "€ " + text.replace(",", " ").replace(".", ",").replace(" ", ".")


def render(tender_id, notice, steps):
    """Write the notice as labelled lines that extraction and search can cite."""
    source = "ANAC" if notice.get("source") == "anac" else "TED"
    lines = [
        f"DATI UFFICIALI DELL'AVVISO {source} (official {source} notice data) — {tender_id}",
        "This is the public notice only. Read the buyer's full documents before bidding.",
        f"Latest published version: {notice['publication-number']}, "
        f"{str(notice.get('publication-date') or '')[:10]}",
        "",
    ]

    def add(label, items):
        lines.extend(f"{label}: {item}" for item in items)

    def italian(value):
        day = "/".join(reversed(value[:10].split("-")))
        return day + (f" ore {value[11:]}" if len(value) > 10 else "")

    add("Stazione appaltante (buyer)", unique(notice.get("buyer-name")))
    add("Oggetto dell'appalto (subject)", unique(notice.get("notice-title")))
    add("Descrizione (description)", unique(notice.get("description-proc")))
    lines.append("")
    add("Termine per la presentazione delle offerte", [italian(value) for value in deadlines(notice)])
    add(
        "Apertura delle offerte (opening)",
        [italian(v[:10]) for v in unique(notice.get("public-opening-date-lot"))],
    )
    currency = unique(notice.get("estimated-value-cur-proc"))
    if not currency or currency == ["EUR"]:
        add("Valore complessivo stimato", [euro(v) for v in unique(notice.get("estimated-value-proc"))])
        add(
            "Accordo quadro, massimo per lotto",
            [euro(v) for v in unique(notice.get("framework-maximum-value-lot"))],
        )
    add("CPV", unique(notice.get("classification-cpv")))
    add("Durata del contratto", durations(notice))
    add(
        "Inizio del contratto (start)",
        [italian(v[:10]) for v in unique(notice.get("contract-duration-start-date-lot"))],
    )
    add(
        "Fine del contratto (end)",
        [italian(v[:10]) for v in unique(notice.get("contract-duration-end-date-lot"))],
    )
    lines.append("")
    add("Lotto (lot)", unique(notice.get("title-lot")))
    add("Descrizione del lotto (lot description)", unique(notice.get("description-lot")))
    add(
        "Requisiti di partecipazione (eligibility)", unique(notice.get("selection-criterion-description-lot"))
    )
    # A "false" flag is often a data-entry default, so only a positive one is reported.
    if "true" in values(notice.get("guarantee-required-lot")):
        details = unique(notice.get("guarantee-required-description-lot")) or ["richiesta (required)"]
        add("Garanzia provvisoria (bid guarantee)", details)
    add("Opzioni (options)", unique(notice.get("option-description-lot")))
    add("Informazioni aggiuntive (additional information)", unique(notice.get("additional-information-lot")))
    links = unique(notice.get("document-url-lot")) + unique(notice.get("submission-url-lot"))
    add("Documenti presso (buyer page)", list(dict.fromkeys(links)))
    if len(steps) > 1:
        lines.extend(["", "Versioni pubblicate (published versions)"])
        lines.extend(
            f"{s['published']} · {s['notice']} · {s['deadline']} {s['reason']}".strip() for s in steps
        )
    return "\n".join(lines) + "\n"


def save_summary(db, tender_id, notice, steps):
    """Give a tender without buyer files a citable summary. Remove it once files arrive."""
    row = db.execute("SELECT local_paths FROM tenders WHERE tender_id=?", (tender_id,)).fetchone()
    paths = json.loads(row[0] or "[]")
    kept = buyer_files(paths)
    if not kept:
        dest = DOCS_DIR / safe_folder(tender_id) / (ANAC_FILE if notice.get("source") == "anac" else TED_FILE)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(render(tender_id, notice, steps), encoding="utf-8")
        kept = [str(dest)]
        written = 1
    else:
        written = 0
    if kept != paths:
        db.execute("UPDATE tenders SET local_paths=? WHERE tender_id=?", (json.dumps(kept), tender_id))
    return written
