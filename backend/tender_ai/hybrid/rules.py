"""Give the results of the existing extractor the same form as LLM answers. It changes no rule."""

from tender_ai.extraction.key_facts import notice_answers
from tender_ai.extraction.requirements import cached_requirements
from tender_ai.hybrid.schema import FIELDS, NONE, STATED

NOTICE = ("deadline", "contract_value", "cpv")


def _clause_values(item):
    """Every figure of one eligibility or penalty clause, in the label format."""
    if item.get("none"):
        return [NONE]
    values = [*item.get("amounts", ())]
    if item.get("value"):
        values.append(item["value"])
    if item.get("share"):
        values.append(f"x{item['share']}")
    values += [
        note.removeprefix("at least ").replace("contract(s)", "contracts")
        for note in item.get("notes", ())
        if note.startswith("at least ") and "contract" in note
    ]
    return values or [STATED]


def rule_answers(pages):
    """Return {field: [answers, best first]} from regular expressions, tables and OCR text."""
    result = {**{field: [] for field in FIELDS}, **notice_answers(pages)}
    for item in cached_requirements(pages):
        if item["kind"] in FIELDS:
            result[item["kind"]] += [
                dict(
                    field=item["kind"],
                    value=value,
                    quote=item["excerpt"],
                    source=item["source"],
                    page=item["page"],
                )
                for value in _clause_values(item)
            ]
    return result
