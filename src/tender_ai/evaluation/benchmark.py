"""Compare the first extracted answer with a fixed, independently labelled example."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from tender_ai.core.config import DATA_DIR
from tender_ai.extraction.extract import amount_key, extract

FIELDS = {"deadline", "contract_value", "cpv", "duration", "guarantee"}


def normalize(field, value):
    """Allow equivalent formatting while preserving digits, units and submission times."""
    if field == "contract_value":
        return amount_key(value)
    if field == "guarantee":
        # The checklist can include both a percentage and a euro amount.
        return value.split("·")[0].replace(" ", "").replace(",", ".")
    if field == "duration":
        value = re.sub(r"(?<=\d)\s*\(\w+\)", "", value)
    return " ".join(value.lower().split())


def load_cases(path):
    """Reject duplicate checks and typos before doing expensive OCR."""
    cases = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("Provide a nonempty list of benchmark cases")
    seen = set()
    for case in cases:
        file = case["file"]
        if not file or file in seen or not case["group"] or not case["expected"]:
            raise ValueError(f"Duplicate or incomplete case for {file}")
        seen.add(file)
        for field, label in case["expected"].items():
            if field not in FIELDS:
                raise ValueError(f"Unknown field {field} in {file}")
            if label is None:
                continue
            if not (
                isinstance(label, list)
                and len(label) == 2
                and isinstance(label[0], str)
                and label[0].strip()
                and type(label[1]) is int
                and label[1] > 0
            ):
                raise ValueError(f"Expected [value, page] or null for {file} {field}")
    return cases


def score(field, label, result):
    """Score the first answer only. A later match cannot rescue a wrong first answer."""
    entries = result["checklist"][field] if field in {"duration", "guarantee"} else result["fields"][field]
    first = entries[0] if entries else {}
    actual = first.get("value", first.get("detail"))
    expected, page = label or (None, None)
    if label is None:
        outcome = "unexpected" if entries else "correct absence"
    elif not actual:
        outcome = "missing"
    elif normalize(field, actual) != normalize(field, expected):
        outcome = "wrong"
    else:
        outcome = "correct"
    return dict(
        field=field,
        expected=expected,
        expected_page=page,
        actual=actual,
        page=first.get("page"),
        outcome=outcome,
        method=first.get("method"),
        candidates=len(entries),
        review=first.get("review", first.get("status") == "review"),
    )


def evaluate(cases, ai):
    """Run each file independently, without supplying TED dates or expected values."""
    rows = []
    skipped = []
    for case in cases:
        path = Path(case["file"])
        if not path.is_file():
            skipped.append(str(path))
            continue
        print(f"Reading {path.name}", flush=True)
        result = extract([path], ai=ai)
        readable = any(p["text"].strip() for d in result["documents"] for p in d["pages"])
        for field, label in case["expected"].items():
            row = score(field, label, result)
            # An empty read cannot prove a field is absent.
            if not readable:
                row["outcome"] = "unreadable"
                row["warnings"] = result["warnings"]
            rows.append(dict(file=str(path), group=case["group"], ai=result["ai"]["status"], **row))
    return rows, skipped


def totals(rows):
    """Keep tests of absent fields out of the value accuracy percentage."""
    positives = [r for r in rows if r["expected"] is not None]
    correct = [r for r in positives if r["outcome"] == "correct"]
    return dict(
        correct=len(correct),
        total=len(positives),
        correct_with_page=sum(r["page"] == r["expected_page"] for r in correct),
        outcomes=dict(Counter(r["outcome"] for r in rows)),
    )


def ratio(n, total):
    return f"{n}/{total} ({n / total:.1%})" if total else "No labelled values"


def markdown(report):
    """Give reviewers a short summary followed by the underlying comparisons."""
    rows = report["checks"]
    stats = report["summary"]
    lines = [
        "# Extraction benchmark",
        "",
        f"Requested mode — {report['mode']}",
        f"Files tested — {len(set(r['file'] for r in rows))} of {report['files']}",
        "",
        f"**Correct first answers — {ratio(stats['correct'], stats['total'])}**",
        "",
        f"Correct value and reference page — {ratio(stats['correct_with_page'], stats['total'])}",
        "",
        "These are development examples. Some scans repeat pages from the buyer PDFs.",
        "A matching value can still need human review. Other candidates are not scored.",
        "",
    ]
    if report["skipped"]:
        lines += [
            "**Incomplete run. Missing files were excluded.**",
            *[f"- {f}" for f in report["skipped"]],
            "",
        ]
    if any(r["ai"] == "unavailable" for r in rows):
        lines += ["**AI unavailable for some files. Rules were used instead.**", ""]
    negatives = [r for r in rows if r["expected"] is None]
    if negatives:
        lines += [
            f"Correctly left blank — {ratio(sum(r['outcome'] == 'correct absence' for r in negatives), len(negatives))}",
            "",
        ]
    for key in ("group", "field"):
        lines += [
            f"## By {key}",
            "",
            "| Name | Correct values | Missing | Wrong | Unreadable |",
            "|---|---|---|---|---|",
        ]
        for name in sorted({r[key] for r in rows}):
            counts = totals([r for r in rows if r[key] == name and r["expected"] is not None])
            o = Counter(counts["outcomes"])
            lines.append(
                f"| {name} | {ratio(counts['correct'], counts['total'])} | {o['missing']} | {o['wrong']} | {o['unreadable']} |"
            )
        lines.append("")
    for case in dict.fromkeys(r["file"] for r in rows):
        lines += [
            f"## `{case}`",
            "",
            "| Field | Expected | First answer | Result | Reference / found page | Review |",
            "|---|---|---|---|---|---|",
        ]
        for r in rows:
            if r["file"] == case:
                lines.append(
                    f"| {r['field']} | {r['expected'] or '—'} | {r['actual'] or '—'} | {r['outcome']} | {r['expected_page'] or '—'} / {r['page'] or '—'} | {'yes' if r['review'] else '—'} |"
                )
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path("benchmarks/cases.json"))
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR / "benchmarks")
    parser.add_argument("--no-ai", action="store_true", help="Use extraction rules alone")
    args = parser.parse_args()
    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    mode = "rules" if args.no_ai else "ai"
    rows, skipped = evaluate(cases, not args.no_ai)
    report = dict(mode=mode, files=len(cases), skipped=skipped, summary=totals(rows), checks=rows)
    folder = args.output_dir
    folder.mkdir(parents=True, exist_ok=True)
    text = markdown(report)
    (folder / f"{mode}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    output = folder / f"{mode}.md"
    output.write_text(text, encoding="utf-8")
    print(text.split("## `")[0])
    print("Full comparisons in", output)
    if not rows:
        raise SystemExit(1)
