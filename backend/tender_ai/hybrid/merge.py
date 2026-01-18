"""Compare the rules with the LLM. A difference is never settled silently."""

from tender_ai.hybrid.rules import NOTICE
from tender_ai.hybrid.schema import same

# Status of a field, and what a person has to do.
STATUS = {
    "agree": "Both methods found the same value.",
    "disagree": "The methods found different values. Check the documents.",
    "rules_only": "Only the rules found a value. Check it.",
    "llm_only": "Only the LLM found a value. Check it.",
    "not_found": "Neither method found a value.",
    "not_run": "The LLM was not used. This is the result of the rules alone.",
    "llm_failed": "The LLM could not be used. This is the result of the rules alone.",
}


def _match(field, left, right):
    if same(field, left, right):
        return True
    # A date without a time does not contradict the same date with one.
    return field == "deadline" and left[:10] == right[:10] and 10 in (len(left), len(right))


def merge(field, rules, llm, without=None):
    """Return the status, the value to show and both sides for one field.

    ``without`` is "not_run" or "llm_failed" when there is no LLM answer to compare with.

    When they disagree, the existing rules stay in front, so nothing changes without a person.
    For the deadline, value and CPV code the rules may list several candidates and only the first
    one counts as their answer. A later candidate that the LLM confirms moves to the front, flagged.
    """
    first = rules[:1] if field in NOTICE else rules
    common = [
        (rule, answer) for rule in first for answer in llm if _match(field, rule["value"], answer["value"])
    ]
    later = [
        (rule, answer)
        for rule in rules[len(first) :]
        for answer in llm
        if _match(field, rule["value"], answer["value"])
    ]
    if without:
        status, shown = without, first
    elif common:
        status = "agree"
        shown = [max(pair, key=lambda answer: len(answer["value"])) for pair in common]
    elif rules and llm:
        status, shown = "disagree", [later[0][0]] if later else first
    elif rules:
        status, shown = "rules_only", first
    elif llm:
        status, shown = "llm_only", llm
    else:
        status, shown = "not_found", []
    values = list(dict.fromkeys(answer["value"] for answer in shown))
    return dict(
        field=field,
        status=status,
        review=status not in ("agree", "not_found"),
        reason=STATUS[status],
        values=values,
        evidence=shown[0] if shown else None,
        rules=rules,
        llm=llm,
    )
