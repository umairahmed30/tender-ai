"""Measure rules, LLM and the hybrid result on the same answer key.

The baseline (rules only) needs no key and costs nothing. With an LLM configured the same
labels are scored three times, so every gain and every loss can be counted.
"""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from tender_ai.core.config import DATA_DIR
from tender_ai.database.connection import database
from tender_ai.evaluation.label_check import FOLDER, SETS, labels, progress, scored
from tender_ai.hybrid.client import Client, configured
from tender_ai.hybrid.pages import buyer_pages
from tender_ai.hybrid.pipeline import load_encoder, run_tender, save_audit
from tender_ai.hybrid.rules import NOTICE
from tender_ai.hybrid.schema import FIELDS, NONE, STATED, same

OUTPUT = DATA_DIR / "benchmarks" / "hybrid"
SYSTEMS = ("rules", "llm", "hybrid")
# Only these sets were never used to write or correct rules.
INDEPENDENT = ("unseen", "new", "fresh")


def load_cases(names, folder=FOLDER):
    """Load label sets. A tender published twice counts once."""
    cases, seen = [], set()
    for name in names:
        for case in json.loads((folder / f"{name}.json").read_text(encoding="utf-8")):
            if case.get("same_as") or case["tender_id"] in seen:
                continue
            seen.add(case["tender_id"])
            cases.append({**case, "set": name})
    return cases


def outcome(field, label, values):
    """Compare a label with the values that a system would show."""
    if label is None:
        return "unexpected" if values else "correct absence"
    if not values:
        return "missing"
    accepted = label[0].split(" or ")
    if STATED in accepted and any(value != NONE for value in values):
        return "correct"
    return "correct" if any(same(field, a, v) for a in accepted for v in values) else "wrong"


def shown(field, found):
    """The values of each system. For the notice fields only the first answer counts."""
    result = {
        "rules": [answer["value"] for answer in found["rules"]],
        "llm": [answer["value"] for answer in found["llm"]],
        "hybrid": found["values"],
    }
    return {name: values[:1] if field in NOTICE else values for name, values in result.items()}


def tender_labels(case):
    """Return {field: (label, file)} for all documents of a tender together.

    ``expected`` in the older sets describes one file. A blank there says nothing about the
    other files, and ``later`` holds a value that a newer document changed.
    """
    one_file = "file" in case
    result = {}
    for field, label in labels(case):
        if one_file and label is None and field in case.get("expected", {}):
            continue
        corrected = case.get("checks", {}).get(field, {}).get("result") == "corrected"
        result[field] = (label, None if corrected else case.get("files", {}).get(field))
    for field, change in case.get("later", {}).items():
        result[field] = (change["label"], change["file"])
    return result


def page_sent(label, path, chosen):
    """Was the page that proves the label among the pages chosen for the LLM?"""
    return (
        [path, label[1]] in [page for group in chosen.values() for page in group] if label and path else None
    )


def score_tender(case, result):
    """Compare the answers for one tender with the answer key, one row for each field."""
    rows = []
    known = tender_labels(case)
    for field in FIELDS:
        if field not in known or not scored(case, field):
            continue
        (label, path), found = known[field], result["fields"][field]
        values = shown(field, found)
        rows.append(
            dict(
                tender_id=case["tender_id"],
                set=case["set"],
                field=field,
                expected=label[0] if label else None,
                page=label[1] if label else None,
                checked=field in case.get("checks", {}),
                page_sent=page_sent(label, path, result["chosen_pages"]),
                status=found["status"],
                review=found["review"],
                values=values,
                **{name: outcome(field, label, values[name]) for name in SYSTEMS},
            )
        )
    return rows


def good(result):
    return result.startswith("correct")


def interval(right, total):
    """95% Wilson interval, because the sets are small."""
    if not total:
        return (0.0, 0.0)
    z, share = 1.96, right / total
    middle = (share + z * z / (2 * total)) / (1 + z * z / total)
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return (max(0.0, middle - spread), min(1.0, middle + spread))


def sign_test(fixed, broken):
    """Chance of a split at least this uneven when neither system is better."""
    changed = fixed + broken
    if not changed:
        return 1.0
    tail = sum(math.comb(changed, k) for k in range(max(fixed, broken), changed + 1)) / 2**changed
    return min(1.0, 2 * tail)


def totals(rows, system):
    """Count how often a system was right, and how often it rightly found nothing."""
    stated = [row for row in rows if row["expected"] is not None]
    absent = [row for row in rows if row["expected"] is None]
    right = sum(good(row[system]) for row in stated)
    return dict(
        right=right,
        stated=len(stated),
        interval=interval(right, len(stated)),
        blank=sum(good(row[system]) for row in absent),
        absent=len(absent),
        outcomes=dict(Counter(row[system] for row in rows)),
        values_shown=sum(len(row["values"][system]) for row in rows),
    )


def compare(rows):
    """Count labels, and also tenders, that the hybrid result fixed or broke."""
    fixed = [row for row in rows if good(row["hybrid"]) and not good(row["rules"])]
    broken = [row for row in rows if good(row["rules"]) and not good(row["hybrid"])]
    net = Counter(row["tender_id"] for row in fixed)
    net.subtract(Counter(row["tender_id"] for row in broken))
    # Labels of one tender depend on each other, so the test counts tenders and not labels.
    better, worse = sum(v > 0 for v in net.values()), sum(v < 0 for v in net.values())
    return dict(
        fixed=len(fixed),
        broken=len(broken),
        better_tenders=better,
        worse_tenders=worse,
        chance=sign_test(better, worse),
    )


def reviews(rows):
    """Are mistakes flagged, and can the values without a flag be trusted?"""
    flagged = [row for row in rows if row["review"]]
    silent = [row for row in rows if not row["review"] and row["values"]["hybrid"]]
    mistakes = [row for row in rows if not good(row["hybrid"])]
    return dict(
        flagged=len(flagged),
        labels=len(rows),
        unflagged_right=sum(good(row["hybrid"]) for row in silent),
        unflagged=len(silent),
        mistakes=len(mistakes),
        mistakes_flagged=sum(row["review"] for row in mistakes),
    )


def verdict(report):
    """One sentence that never claims more than the numbers show."""
    if not report["llm_run"]:
        return (
            "The LLM was not run. These are baseline numbers only, and nothing can be said about improvement."
        )
    if report["failures"]:
        return (
            f"Failed LLM calls: {report['failures']}. So the comparison is incomplete. Run the command again. "
            "Finished answers are saved and not paid for twice."
        )
    found = report["independent"]["comparison"]
    change = f"{found['fixed']} labels fixed, {found['broken']} broken"
    if found["fixed"] <= found["broken"]:
        return f"The hybrid result is not better than the rules ({change})."
    if found["chance"] >= 0.05:
        return f"The hybrid result looks better ({change}), but with this few tenders it can be chance."
    text = f"The hybrid result is better than the rules on these tenders ({change})."
    if report["checked"] < report["labels"]:
        text += " The answer key is not fully checked by a person yet, so treat this as provisional."
    return text


def section(rows, llm_run):
    """Summarize one group of answer keys, as a whole and by field."""
    systems = SYSTEMS if llm_run else ("rules",)
    result = dict(
        tenders=len({row["tender_id"] for row in rows}),
        totals={name: totals(rows, name) for name in systems},
        fields={
            field: {name: totals([row for row in rows if row["field"] == field], name) for name in systems}
            for field in FIELDS
        },
    )
    if llm_run:
        result |= dict(comparison=compare(rows), reviews=reviews(rows))
    return result


def build_report(cases, results):
    """Put all measurements together. Keys that were never used to write rules are counted apart."""
    rows = [
        row
        for case in cases
        if case["tender_id"] in results
        for row in score_tender(case, results[case["tender_id"]])
    ]
    calls = [call for result in results.values() for call in result["calls"]]
    llm_run = bool(calls)
    placed = [row for row in rows if row["page_sent"] is not None]
    rejected = Counter(
        reason.split(" It stands")[0]
        for result in results.values()
        for entry in result["rejected"]
        for reason in entry["reasons"]
    )
    usage = Counter()
    for call in calls:
        usage.update(
            {k: v for k, v in call.get("usage", {}).items() if k in ("prompt_tokens", "completion_tokens")}
        )
    report = dict(
        llm_run=llm_run,
        versions=next(iter(results.values()))["versions"] if results else {},
        tenders=len(results),
        not_read=[case["tender_id"] for case in cases if case["tender_id"] not in results],
        labels=len(rows),
        checked=sum(row["checked"] for row in rows),
        key_state=progress(cases),
        pages=dict(right=sum(row["page_sent"] for row in placed), total=len(placed)),
        failures=sum("error" in call for call in calls),
        rejected=dict(rejected),
        usage=dict(usage),
        independent=section([row for row in rows if row["set"] in INDEPENDENT], llm_run),
        used_before=section([row for row in rows if row["set"] not in INDEPENDENT], llm_run),
        rows=rows,
    )
    report["verdict"] = verdict(report)
    return report


def share(right, total):
    return f"{right}/{total} ({right / total:.0%})" if total else "none"


def markdown(report):
    """Write the report as text for people."""
    versions = report["versions"]
    lines = [
        "# Rules, LLM and hybrid extraction",
        "",
        f"**{report['verdict']}**",
        "",
        f"- Tenders: {report['tenders']}. Labels: {report['labels']}. {report['key_state']}",
        f"- Page that proves the label was chosen for the LLM: {share(**{k: report['pages'][k] for k in ('right', 'total')})}, "
        f"using {versions.get('page_choice')}",
        f"- Rules {versions.get('rules')}, prompt {versions.get('prompt')}, model {versions.get('model') or 'not run'}",
    ]
    if report["not_read"]:
        lines.append(f"- No saved pages, not scored: {', '.join(report['not_read'])}")
    if report["llm_run"]:
        usage = report["usage"]
        lines += [
            f"- Tokens: {usage.get('prompt_tokens', 0):,} read, {usage.get('completion_tokens', 0):,} written. "
            f"Failed calls: {report['failures']}",
            f"- Rejected LLM answers: {sum(report['rejected'].values())}",
            *[
                f"  - {count}x {reason}"
                for reason, count in sorted(report["rejected"].items(), key=lambda x: -x[1])
            ],
        ]
    for key, title in (
        ("independent", "Tenders never used to write rules"),
        ("used_before", "Tenders used before (for information only)"),
    ):
        part = report[key]
        if not part["tenders"]:
            continue
        lines += ["", f"## {title}", "", f"{part['tenders']} tenders.", ""]
        lines += [
            "| System | Stated values right | 95% range | Correctly left blank | Values shown |",
            "|---|---|---|---|---|",
        ]
        for name, found in part["totals"].items():
            low, high = found["interval"]
            lines.append(
                f"| {name} | {share(found['right'], found['stated'])} | {low:.0%} to {high:.0%} "
                f"| {share(found['blank'], found['absent'])} | {found['values_shown']} |"
            )
        lines += [
            "",
            "| Field | " + " | ".join(part["totals"]) + " |",
            "|---|" + "---|" * len(part["totals"]),
        ]
        for field, systems in part["fields"].items():
            cells = [share(found["right"], found["stated"]) for found in systems.values()]
            lines.append(f"| {field} | {' | '.join(cells)} |")
        if "comparison" in part:
            change, flags = part["comparison"], part["reviews"]
            lines += [
                "",
                f"- Hybrid against rules: {change['fixed']} labels fixed, {change['broken']} broken. "
                f"{change['better_tenders']} tenders better, {change['worse_tenders']} worse. "
                f"Chance of this without a real difference: {change['chance']:.1%}",
                f"- Flagged for a person: {share(flags['flagged'], flags['labels'])}",
                f"- Values without a flag that are right: {share(flags['unflagged_right'], flags['unflagged'])}",
                f"- Mistakes that were flagged: {share(flags['mistakes_flagged'], flags['mistakes'])}",
            ]
    lines += ["", "## Mistakes and differences", ""]
    lines += ["| Tender | Field | Expected | Rules | LLM | Status |", "|---|---|---|---|---|---|"]
    names = SYSTEMS if report["llm_run"] else ("rules",)
    for row in report["rows"]:
        if all(good(row[name]) for name in names):
            continue
        cells = [", ".join(row["values"][name]) or "nothing" for name in ("rules", "llm")]
        if not report["llm_run"]:
            cells[1] = "not run"
        lines.append(
            f"| {row['tender_id']} | {row['field']} | {row['expected'] or 'nothing'} | {cells[0]} | {cells[1]} | {row['status']} |"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sets", nargs="+", choices=SETS, default=list(SETS))
    parser.add_argument("--limit", type=int, help="Only the first tenders, for a cheap trial")
    parser.add_argument("--baseline", action="store_true", help="Rules only, without the LLM")
    parser.add_argument("--wording-only", action="store_true", help="Choose pages without the local AI model")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    use_llm = configured() and not args.baseline
    if not use_llm and not args.baseline:
        print("TENDER_LLM_API_KEY and TENDER_LLM_MODEL are not set. Measuring the rules only.")
    local = None if args.wording_only else load_encoder()
    if not local and not args.wording_only:
        print("The local AI model is missing, so pages are chosen by wording only. Run setup-ai to add it.")
    client = Client() if use_llm else None
    cases, results, characters = load_cases(args.sets)[: args.limit], {}, 0
    with database(initialize=True) as db:
        for number, case in enumerate(cases, 1):
            tender_id = case["tender_id"]
            if not buyer_pages(db, tender_id):
                continue
            result = run_tender(db, tender_id, client=client, encoder=local)
            results[tender_id] = result
            characters += result["characters"]
            if client:
                save_audit(result)
            print(f"{number}/{len(cases)} {tender_id}", flush=True)
    if not results:
        parser.exit(1, "None of these tenders has saved pages.\n")
    report = build_report(cases, results)
    # Tokens of Italian text are roughly 3.5 characters long.
    report["characters"] = characters
    folder = args.output_dir or OUTPUT
    folder.mkdir(parents=True, exist_ok=True)
    name = "comparison" if report["llm_run"] else "baseline"
    text = markdown(report)
    (folder / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / f"{name}.md").write_text(text, encoding="utf-8")
    print()
    print(text.split("## Mistakes")[0])
    if not client:
        print(f"An LLM would read about {characters / 3.5 / 1000:,.0f} thousand tokens for these tenders.")
    print("Every difference is listed in", folder / f"{name}.md")
