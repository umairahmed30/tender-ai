"""Explain how much support the extracted text provides for each field."""

import re

from tender_ai.extraction.deadlines import DATE, deadline_hint, normalize_date

LABELS = {
    "deadline": "Deadline",
    "contract_value": "Contract value",
    "cpv": "CPV",
    "eligibility": "Eligibility",
    "penalties": "Penalties",
}
STATUS = {"supported": "Supported", "review": "Needs review", "missing": "Missing"}


def cited(key, item, page_text):
    """Check both the passage and its value, allowing normalized dates and CPV codes."""
    text = " ".join(item["evidence"].split())
    if not text or text not in page_text:
        return False
    value = item["value"]
    if key == "deadline":
        return any(normalize_date(m, text[: m.start()]) == value for m in DATE.finditer(text))
    if key == "cpv":
        return any(
            re.sub(r"\s", "", m[0]).replace("–", "-") == value
            for m in re.finditer(r"\b\d{8}(?:\s*[-–]\s*\d\b)?\b", text)
        )
    return bool(value) and value in text


def verify_fields(fields, documents, deadline, competing_amounts):
    """Check extracted values against their source pages and flag uncertain results."""
    pages = {
        (doc["path"], p["number"]): (" ".join(p["text"].split()), p["review"])
        for doc in documents
        for p in doc["pages"]
    }
    checks = {}
    for key, items in fields.items():
        if not items:
            if key == "deadline" and deadline["status"] == "ted_only":
                checks[key] = dict(
                    status="review",
                    reasons=[
                        "Only the date of the notice is available. Confirm the cutoff time.",
                        deadline_hint(deadline),
                    ],
                )
            else:
                checks[key] = dict(status="missing", reasons=["No matching passage found in the files read."])
            continue
        reasons = []
        if key == "deadline":
            if deadline["status"] == "review":
                reasons.append("Dates or times differ. Check the latest notice and applicable lot.")
            if not any(len(v) > 10 for v in deadline["document_values"]):
                reasons.append("The submission time is missing.")
        elif key == "contract_value":
            if any(i["basis"] == "optional services" for i in items):
                reasons.append("An optional service has its own estimate. Check whether it applies.")
            if any(not re.search(r"€|\bEUR(?:O)?\b", i["value"], re.I) for i in items):
                reasons.append("Currency is not printed with the amount. Check the table heading.")
            if competing_amounts:
                reasons.append("Several amounts appear. Check the lot, base price and options.")
            if all(i["basis"] == "possible related amount" for i in items):
                reasons.append("No clearly labelled contract price found.")
        elif key == "eligibility":
            if all(i["source"].lower().endswith(".xml") for i in items):
                reasons.append("Only XML evidence found. A questionnaire may ask about optional criteria.")
            reasons.append("Check which requirements apply to this bidder and lot.")
        elif key == "penalties":
            reasons.append("Check the trigger, rate, duration and cap in the full clause.")
        elif key == "cpv" and len({i["value"] for i in items}) > 1:
            reasons.append("Several codes appear. Identify the main code for the lot.")

        for item in items:
            text, warning = pages.get((item["source"], item["page"]), ("", ""))
            item["citation_checked"] = cited(key, item, text)
            if not item["citation_checked"]:
                reasons.append("The value or passage could not be confirmed on its cited page.")
            if warning:
                reasons.append("The source page has a reading warning.")
            if item["method"].endswith("ocr"):
                reasons.append("Check the OCR text against the original image.")
            if item["extractor"] == "semantic":
                reasons.append("AI suggested a passage. Confirm its meaning.")
            if key == "cpv" and "-" not in item["value"]:
                reasons.append("The CPV check digit is missing.")
        if reasons:
            for item in items:
                item["review"] = True
            checks[key] = dict(status="review", reasons=list(dict.fromkeys(reasons)))
        else:
            reason = "The value appears in the cited text with no conflicting match detected."
            if key == "deadline" and deadline["status"] == "same_date":
                reason = "The date agrees with the official notice. The document supplies the time."
            checks[key] = dict(status="supported", reasons=[reason])
    return checks
