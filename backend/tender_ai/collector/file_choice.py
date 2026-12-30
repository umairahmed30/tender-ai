"""Choose which attachments from a buyer portal are worth downloading.

Buyers publish many files per tender (notices, award decisions, forms). This
module classifies them by filename/link text into selected, skipped or review,
and extracts the selected entries from ZIP packages. It deliberately does not
download anything itself; callers stream the chosen files.
"""

import hashlib
import re
import subprocess
import unicodedata
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

# Filename/link words that indicate a bid or contract document.
RELEVANT = re.compile(
    r"manuale operativo|procedura multilotto oepv|protocollo unico descrizione api|"
    r"ct all (?:1 tabelle|d reportistica)|"
    r"disciplinare|capitolato|\bbando\b|\bbandogara\b|specifiche tecniche|norme tecniche|"
    r"(?:domanda|istanza) (?:di )?partecipazione|istanza (?:di )?ammissione|"
    r"istruzioni tecniche|schema (?:(?:di|del) )?contratto|contract terms|draft contract|"
    r"offerta (?:eco|tecnica)|dichiarazion|dichirazione|dich equivalenza|"
    r"\be?dgue\b|\bespd\b|patto (?:di |d)?integrit|sopralluogo|"
    r"codice (?:di comportamento|comportamentale)|prot(?:ocollo)? (?:di )?legalit|"
    r"schema di aq|condizioni di assicurazione|garanzia provvisoria|garanzie per la stipula|"
    r"relazione tecnica|schema giustificativi|fac simile familiari conviventi|istruzioni operative|"
    r"schema off economica|dich (?:pantouflage|avvalimento)|scheda (?:di manutenzione|tecnica)|clausole privacy|"
    r"posticipo termini|anticorruzione e trasparenza|duvri|dich sost|valutazione nis2 per fornitori|"
    r"progetto del servizio|incidenza voci costo|dgue\s*request|costo (?:della )?manodopera|allegati csa|avviso integrativo|"
    r"criteri di valutazione|modalita tecniche utilizzo|allegati amministrativi|"
    r"computo metrico|elenco prezzi|tracciabilit|p f t e|"
    r"\bcsa\b|schema (?:di )?accordo quadro|requisiti minimi|condizioni generali (?:di )?contratto|avvalimento|caratteristiche tecniche|"
    r"sospensione|ripristino (?:della )?gara|"
    r"rettifica|errata corrige|chiariment|proroga|addend(?:um|a)|clarification|"
    r"bidding instructions|instructions to (?:tenderers|bidders)|technical specification|"
    r"application form|price (?:form|schedule)|pricing schedule|bid form|bill of quantities"
)
# Filename/link words that are clearly not part of the bid pack.
UNRELATED = re.compile(
    r"ct all (?:[24] richiesta integrazione|3 modulo di reclamo|c richiesta di approvv)|"
    r"brochure|verbale (?:di |della )?commissione|^commissione\b|"
    r"appalto aggiudicato|award decision|determina(?: di| a| registro|diimpegno)"
)


# TuttoGare and ASMECOMM send visitors home when a tender page is not public yet.
UNPUBLISHED = "Needs review: the buyer has not published this tender page yet. Retry in a few days"


def unpublished(body):
    """Recognize the tiny redirect page used for tenders that are not public yet."""
    return len(body) < 500 and bool(re.search(rb"http-equiv=.refresh.[^>]*url=/index\.php", body, re.I))


# Files added by a person keep their own name after this prefix.
MANUAL = "manual-"


def clean_name(name):
    """Reduce an uploaded or archived name to one safe file name of limited length."""
    name = re.sub(r"[\x00-\x1f\x7f/:*?\"<>|]", "_", name.replace("\\", "/").rsplit("/", 1)[-1])
    path = Path(name.strip(" .") or "document")
    suffix = path.suffix[:12]
    # File systems limit names to 255 bytes, and a prefix is still added.
    stem = path.name.removesuffix(path.suffix).encode()[:180].decode(errors="ignore")
    return stem + suffix


def added_by_hand(path):
    return Path(path).name.startswith((MANUAL, "buyer-manual-"))


def readable_name(path):
    """Show the name that a person gave, without our prefix."""
    return re.sub(rf"^{MANUAL}(?:[0-9a-f]{{8}}-)?(?=.)", "", Path(path).name)


def normalize(label):
    """Lowercase, de-accent and reduce a label to plain words."""
    text = unicodedata.normalize("NFKD", unquote(label).casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def selection(label):
    """Classify one attachment label as selected, skipped or review.

    Returns (decision, human-readable reason). "review" means the file may be
    useful but the heuristic cannot decide safely.
    """
    text = normalize(label)
    if RELEVANT.search(text):
        return "selected", "Bid or contract document"
    if UNRELATED.search(text):
        return "skipped", "Buyer administration or general information"
    return "review", "Document purpose unclear"


PACKAGE = re.compile(
    r"documentazione|documenti.di.gara|atti.di.gara|tender.documents|procurement.documents", re.I
)


def extract_selected(
    bundle, folder, prefix, report, known_files=None, member_names=None, *, keep_names=False
):
    """Extract the useful members of a tender ZIP, including nested ZIPs.

    Safety limits prevent zip bombs or accidental mass extraction. Files are
    deduplicated by SHA-256 across the whole tender. `member_names` maps saved
    paths back to their original archive member names for later reporting.
    `keep_names` keeps readable file names, for packages added by a person.
    """
    if known_files is None:
        known_files = {}
    remaining_bytes = 100_000_000
    remaining_files = 50

    def extract(archive, key, depth):
        """Yield the useful files of one ZIP. A ZIP inside it is opened too, but only one level deep."""
        nonlocal remaining_bytes, remaining_files
        selected = []

        # Read the central directory first and decide before extracting.
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = Path(member.filename).name
            decision, reason = selection(name)
            if name.casefold() == "request.xml" and member.file_size <= 5_000_000:
                with archive.open(member) as document:
                    if b"QualificationApplicationRequest" in document.read(1024):
                        decision = "selected"
            if decision == "skipped":
                continue
            extension = Path(name.lower().removesuffix(".p7m")).suffix
            # Recurse only into top-level nested packages that look relevant.
            if extension == ".zip" and depth == 0 and (decision == "selected" or PACKAGE.search(name)):
                selected.append(member)
            elif decision == "review":
                report(f"Needs review: {member.filename}: {reason}")
            elif extension not in (".pdf", ".docx", ".xlsx", ".rtf", ".xml", ".doc", ".xls", ".odt", ".ods"):
                report(f"Needs review: unsupported archive member {member.filename}")
            else:
                selected.append(member)
        # Enforce the limits before spending time on decompression.
        remaining_files -= len(selected)
        remaining_bytes -= sum(m.file_size for m in selected)
        if remaining_files < 0 or remaining_bytes < 0:
            raise ValueError("Tender package exceeds extraction limits")
        with TemporaryDirectory(dir=folder) as tmp:
            for member in selected:
                extension = Path(member.filename.lower().removesuffix(".p7m")).suffix
                # Deterministic, filesystem-safe name: prefix + member hash.
                digest = hashlib.sha256(member.filename.encode()).hexdigest()[:12]
                dest = folder / f"buyer-{key}-{digest}{extension}"
                if keep_names:
                    member_name = clean_name(member.filename).removesuffix(".p7m")
                    dest = (
                        folder / f"{MANUAL}{hashlib.sha256(dest.name.encode()).hexdigest()[:8]}-{member_name}"
                    )
                content = archive.read(member)

                # Signed members contain the real PDF/DOCX after verification.
                if member.filename.lower().endswith(".p7m"):
                    try:
                        result = subprocess.run(
                            ["openssl", "cms", "-verify", "-binary", "-noverify", "-inform", "DER"],
                            input=content,
                            capture_output=True,
                            check=True,
                            timeout=30,
                        )
                    except (OSError, subprocess.SubprocessError):
                        report(f"Needs review: cannot read signed member {member.filename}")
                        continue
                    content = result.stdout

                # Recurse one level into nested ZIP packages.
                if extension == ".zip":
                    nested = Path(tmp) / dest.name
                    nested.write_bytes(content)
                    del content
                    try:
                        with zipfile.ZipFile(nested) as inner:
                            yield from extract(inner, f"{key}-{digest}", depth + 1)
                    except zipfile.BadZipFile:
                        report(f"Needs review: invalid ZIP {member.filename}")
                    continue
                if not content or (extension == ".pdf" and not content.startswith(b"%PDF-")):
                    report(f"Needs review: invalid file {member.filename}")
                    continue

                # Do not save the same document twice under different names.
                checksum = hashlib.sha256(content).digest()
                if checksum in known_files:
                    if member_names is not None:
                        member_names[str(known_files[checksum])] = member.filename
                    yield known_files[checksum]
                    continue
                staged = Path(tmp) / dest.name
                staged.write_bytes(content)
                staged.replace(dest)
                known_files[checksum] = dest
                if member_names is not None:
                    member_names[str(dest)] = member.filename
                report(f"Extracted {member.filename}")
                yield dest

    yield from extract(bundle, prefix, 0)
