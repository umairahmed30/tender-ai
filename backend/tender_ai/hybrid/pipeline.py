"""Run the hybrid extraction for one tender and write down how every value was found."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from tender_ai.core.config import DATA_DIR
from tender_ai.database.connection import database
from tender_ai.extraction.requirements import RULES_VERSION
from tender_ai.hybrid.client import Client, LLMError, configured, read_items
from tender_ai.hybrid.merge import merge
from tender_ai.hybrid.pages import buyer_pages, relevant_pages
from tender_ai.hybrid.rules import rule_answers
from tender_ai.hybrid.schema import GROUPS, answer_schema, instructions, prompt_version, same
from tender_ai.hybrid.validate import check

AUDIT = DATA_DIR / "hybrid" / "tenders"


def page_message(pages):
    """Write the pages for the model. The header gives the page number to cite."""
    files = list(dict.fromkeys(page["source"] for page in pages))
    return "\n\n".join(
        f"=== PAGE {page['page']} OF DOCUMENT {files.index(page['source']) + 1} ===\n{page['sent']}"
        for page in pages
    )


def ask_group(client, group, pages):
    """Ask for one group of fields. Returns the accepted and rejected answers and a call record."""
    record = dict(
        group=group,
        pages=[{key: page[key] for key in ("source", "page", "found_for")} for page in pages],
    )
    if not pages:
        return [], [], {**record, "skipped": "No page has words about this."}
    try:
        answer = client.ask(instructions(group), page_message(pages), answer_schema(group))
        record |= {key: answer[key] for key in ("request", "model", "usage", "cached", "settings")}
        record["answer"] = answer["content"]
        items = read_items(answer["content"])
    except LLMError as exc:
        return [], [], {**record, "error": str(exc)}
    accepted, rejected = [], []
    for item in items:
        found, reasons = check(item, pages)
        if found and found["field"] not in GROUPS[group]:
            found, reasons = None, ["This was not asked for."]
        if not found:
            rejected.append(dict(answer=item, reasons=reasons))
        elif not any(
            same(found["field"], found["value"], old["value"]) and found["field"] == old["field"]
            for old in accepted
        ):
            accepted.append(found)
    return accepted, rejected, record


def run_tender(db, tender_id, *, client=None, encoder=None):
    """Return the audit record of one tender. Without a client only the rules answer."""
    saved = buyer_pages(db, tender_id)
    rules = rule_answers(saved)
    pages = relevant_pages(db, tender_id, encoder)
    calls, accepted, rejected, without = [], [], [], {}
    if client:
        with ThreadPoolExecutor(len(GROUPS)) as pool:
            results = list(pool.map(lambda group: ask_group(client, group, pages[group]), GROUPS))
        for good, bad, record in results:
            accepted += good
            rejected += bad
            calls.append(record)
            if "error" in record:
                without |= dict.fromkeys(GROUPS[record["group"]], "llm_failed")
    else:
        without = {field: "not_run" for fields in GROUPS.values() for field in fields}
    fields = {
        field: merge(field, rules[field], [a for a in accepted if a["field"] == field], without.get(field))
        for group in GROUPS.values()
        for field in group
    }
    return dict(
        tender_id=tender_id,
        created=datetime.now(UTC).isoformat(timespec="seconds"),
        versions=dict(
            rules=RULES_VERSION,
            prompt=prompt_version(),
            model=client.model if client else None,
            page_choice="meaning and wording" if encoder else "wording only",
        ),
        saved_pages=len(saved),
        fields=fields,
        rejected=rejected,
        calls=calls,
        characters=sum(len(page["sent"]) for chosen in pages.values() for page in chosen),
        chosen_pages={
            group: [[page["source"], page["page"]] for page in chosen] for group, chosen in pages.items()
        },
    )


def save_audit(result, folder=None):
    """Keep everything about one tender in a file, so that a person can see how each answer came about."""
    folder = Path(folder or AUDIT)
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{result['tender_id']}.json"
    with NamedTemporaryFile("w", dir=folder, encoding="utf-8", delete=False) as temporary:
        json.dump(result, temporary, ensure_ascii=False, indent=2)
    Path(temporary.name).replace(file)
    return file


def load_encoder():
    """Return the local multilingual model, or None when it is not installed."""
    try:
        from tender_ai.ai.semantic import encoder

        return encoder()
    except (ImportError, OSError, RuntimeError):
        return None
    except Exception as exc:  # The model runtime raises its own error types for missing files.
        if "onnx" in type(exc).__module__ or "NoSuchFile" in type(exc).__name__ or type(exc) is Exception:
            return None
        raise


def main():
    """Compare rules and LLM for one tender."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tender_id")
    parser.add_argument("--rules-only", action="store_true", help="Do not call the LLM")
    args = parser.parse_args()
    if not args.rules_only and not configured():
        parser.error("Set TENDER_LLM_API_KEY and TENDER_LLM_MODEL in .env, or use --rules-only.")
    local = load_encoder()
    if not local:
        print("The local AI model is missing, so pages are chosen by wording only. Run setup-ai to add it.")
    with database(initialize=True) as db:
        if not buyer_pages(db, args.tender_id):
            parser.error("No pages of buyer documents are saved for this tender.")
        result = run_tender(db, args.tender_id, client=None if args.rules_only else Client(), encoder=local)
    file = save_audit(result)
    for field, found in result["fields"].items():
        mark = "CHECK" if found["review"] else "ok"
        print(f"{mark:5} {field:15} {', '.join(found['values']) or 'nothing found'}")
        if evidence := found["evidence"]:
            print(f"      {Path(evidence['source']).name}, p. {evidence['page']}: {evidence['quote'][:200]}")
        if found["status"] == "disagree":
            for name in ("rules", "llm"):
                print(f"      {name}: {', '.join(answer['value'] for answer in found[name][:3])}")
    if result["rejected"]:
        print(f"{len(result['rejected'])} LLM answers rejected, because the page does not prove them.")
    for call in result["calls"]:
        if "error" in call:
            print(f"{call['group']}: {call['error']}")
    print("Full record in", file)
