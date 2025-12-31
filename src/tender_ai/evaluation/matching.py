"""Run labelled matching expectations against the saved tender database.

The benchmark checks concrete decisions and signal statuses for a handful of
notices, then verifies the same expectations when the whole database is ranked.
It is intentionally evidence-first: a pass with no citation is reported as a
failure, and a missing local notice is skipped rather than treated as correct.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from tender_ai.core.config import DATA_DIR
from tender_ai.database.connection import database
from tender_ai.matching.engine import DECISION_ORDER, evaluate_database
from tender_ai.matching.services import validate_profile

SIGNAL_STATUSES = {"pass", "fail", "review", "unknown", "not_applicable"}


def load_benchmark(path):
    """Load and validate profiles, cases and the optional aggregate block."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("The matching benchmark must be a JSON object")

    profiles = payload.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        raise ValueError("The benchmark needs a nonempty profiles object")
    for name, profile in profiles.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Profile names must be nonempty strings")
        validate_profile(profile)

    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("The benchmark needs a nonempty cases list")
    seen = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Every case must be an object")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise ValueError("Every case needs a unique id")
        seen.add(case_id)
        if not isinstance(case.get("tender_id"), str) or not case["tender_id"].strip():
            raise ValueError(f"Case {case_id} needs a tender_id")
        profile = case.get("profile")
        if isinstance(profile, dict):
            validate_profile(profile)
        elif profile not in profiles:
            raise ValueError(f"Case {case_id} references an unknown profile")
        expected = case.get("expected")
        if not isinstance(expected, dict) or not expected:
            raise ValueError(f"Case {case_id} needs an expected object")
        _validate_expected(expected, case_id)

    aggregate = payload.get("aggregate")
    if aggregate is not None:
        if not isinstance(aggregate, dict):
            raise ValueError("aggregate must be an object")
        profile = aggregate.get("profile")
        if isinstance(profile, dict):
            validate_profile(profile)
        elif profile not in profiles:
            raise ValueError("aggregate references an unknown profile")
        decisions = aggregate.get("expected_decisions")
        if not isinstance(decisions, dict) or not decisions:
            raise ValueError("aggregate needs expected_decisions")
        for tender_id, decision in decisions.items():
            if not isinstance(tender_id, str) or decision not in DECISION_ORDER:
                raise ValueError("aggregate decisions must use known decisions")
    return dict(profiles=profiles, cases=cases, aggregate=aggregate)


def _validate_expected(expected, case_id):
    """Reject typos in decisions, signal names, scores and citations."""
    decision = expected.get("decision")
    if decision is not None and decision not in DECISION_ORDER:
        raise ValueError(f"Case {case_id} has an unknown decision")
    signals = expected.get("signals") or {}
    if not isinstance(signals, dict):
        raise ValueError(f"Case {case_id} signals must be an object")
    for name, status in signals.items():
        if name not in {"services", "cpv", "region", "turnover", "eligibility", "deadline"}:
            raise ValueError(f"Case {case_id} has an unknown signal {name}")
        if status not in SIGNAL_STATUSES:
            raise ValueError(f"Case {case_id} has an unknown signal status {status}")
    for key in ("min_score", "max_score"):
        value = expected.get(key)
        if value is not None and (not isinstance(value, (int, float)) or not 0 <= value <= 100):
            raise ValueError(f"Case {case_id} {key} must be between 0 and 100")
    evidence = expected.get("evidence_contains") or {}
    if not isinstance(evidence, dict) or not all(
        isinstance(name, str) and isinstance(text, str) and text.strip() for name, text in evidence.items()
    ):
        raise ValueError(f"Case {case_id} evidence_contains must map signals to text")
    if not any(
        (
            decision,
            signals,
            expected.get("min_score") is not None,
            expected.get("max_score") is not None,
            evidence,
        )
    ):
        raise ValueError(f"Case {case_id} has no checks")


def resolve_profile(spec, profiles):
    """Return a validated profile from an inline object or a named reference."""
    profile = spec if isinstance(spec, dict) else profiles[spec]
    validate_profile(profile)
    return profile


def signal_map(result):
    """Return signal statuses keyed by name."""
    return {signal["name"]: signal["status"] for signal in result["signals"]}


def signal_evidence(result, name):
    """Collect citation labels and excerpts for one signal."""
    for signal in result["signals"]:
        if signal["name"] != name:
            continue
        parts = []
        for item in signal.get("evidence") or []:
            if isinstance(item, dict):
                parts.append(str(item.get("label") or ""))
                parts.append(str(item.get("excerpt") or ""))
                parts.append(str(item.get("source") or ""))
            else:
                parts.append(str(item))
        return " ".join(parts)
    return ""


def check_result(result, expected):
    """Compare one engine result with the labelled expectations."""
    failures = []
    decision = expected.get("decision")
    if decision and result["decision"] != decision:
        failures.append(f"decision: expected {decision}, got {result['decision']}")
    statuses = signal_map(result)
    for name, wanted in (expected.get("signals") or {}).items():
        actual = statuses.get(name, "missing")
        if actual != wanted:
            failures.append(f"{name}: expected {wanted}, got {actual}")
    if expected.get("min_score") is not None and result["score"] < expected["min_score"]:
        failures.append(f"score: {result['score']} < {expected['min_score']}")
    if expected.get("max_score") is not None and result["score"] > expected["max_score"]:
        failures.append(f"score: {result['score']} > {expected['max_score']}")
    for name, text in (expected.get("evidence_contains") or {}).items():
        haystack = signal_evidence(result, name).casefold()
        if text.casefold() not in haystack:
            failures.append(f"{name}: evidence does not contain {text!r}")
    return failures


def row_from_result(kind, identifier, result, expected):
    """Build a report row from an engine result and its expectations."""
    failures = check_result(result, expected)
    return {
        "kind": kind,
        "id": identifier,
        "tender_id": result["tender_id"],
        "title": result["title"],
        "buyer": result["buyer"],
        "deadline": result["deadline"],
        "score": result["score"],
        "expected": expected,
        "actual": {
            "decision": result["decision"],
            "score": result["score"],
            "signals": signal_map(result),
        },
        "failures": failures,
        "outcome": "correct" if not failures else "wrong",
    }


def skipped_row(kind, identifier, tender_id, reason):
    """Build a skipped row for a notice that is absent from the local DB."""
    return {
        "kind": kind,
        "id": identifier,
        "tender_id": tender_id,
        "title": "",
        "buyer": "",
        "deadline": None,
        "score": None,
        "expected": {},
        "actual": {},
        "failures": [reason],
        "outcome": "skipped",
    }


def evaluate_case(db, case, profiles, today=None):
    """Evaluate one labelled notice and return a report row."""
    profile = resolve_profile(case["profile"], profiles)
    screening_date = today or case.get("today")
    results = evaluate_database(
        db,
        profile,
        tender_id=case["tender_id"],
        today=screening_date,
    )
    if not results:
        return skipped_row("case", case["id"], case["tender_id"], "Notice not found in the local database")
    return row_from_result("case", case["id"], results[0], case["expected"])


def evaluate_aggregate(db, aggregate, profiles, today=None):
    """Rank the whole database and check the labelled decisions for known notices."""
    if not aggregate:
        return [], {}
    profile = resolve_profile(aggregate["profile"], profiles)
    screening_date = today or aggregate.get("today")
    results = evaluate_database(db, profile, today=screening_date)
    by_id = {result["tender_id"]: result for result in results}
    rows = []
    for tender_id, decision in aggregate["expected_decisions"].items():
        result = by_id.get(tender_id)
        if result is None:
            rows.append(
                skipped_row(
                    "aggregate",
                    f"aggregate:{tender_id}",
                    tender_id,
                    "Notice not found in the local database",
                )
            )
            continue
        rows.append(
            row_from_result(
                "aggregate",
                f"aggregate:{tender_id}",
                result,
                {"decision": decision},
            )
        )
    distribution = dict(Counter(result["decision"] for result in results))
    return rows, {"evaluated": len(results), "decisions": distribution}


def evaluate(benchmark, db, today=None):
    """Evaluate labelled cases and aggregate decisions in one pass."""
    rows = [evaluate_case(db, case, benchmark["profiles"], today) for case in benchmark["cases"]]
    aggregate_rows, aggregate_info = evaluate_aggregate(
        db, benchmark.get("aggregate"), benchmark["profiles"], today
    )
    return rows + aggregate_rows, aggregate_info


def totals(rows):
    """Count correct checks, excluding notices that were not available locally."""
    scored = [row for row in rows if row["outcome"] != "skipped"]
    return {
        "correct": sum(row["outcome"] == "correct" for row in scored),
        "total": len(scored),
        "skipped": sum(row["outcome"] == "skipped" for row in rows),
        "outcomes": dict(Counter(row["outcome"] for row in rows)),
    }


def ratio(n, total):
    """Format a count as a ratio and percentage."""
    return f"{n}/{total} ({n / total:.1%})" if total else "no checks"


def markdown(report):
    """Render a concise benchmark summary followed by the underlying rows."""
    stats = report["summary"]
    lines = [
        "# Matching benchmark",
        "",
        f"**Correct expectations — {ratio(stats['correct'], stats['total'])}**",
        "",
    ]
    if report["aggregate"]:
        info = report["aggregate"]
        distribution = ", ".join(
            f"{count} {decision}" for decision, count in sorted(info["decisions"].items())
        )
        lines += [
            f"Full database: {info['evaluated']} notices evaluated ({distribution or 'none'}).",
            "",
        ]
    if stats["skipped"]:
        lines += [
            f"**Skipped — {stats['skipped']} checks because the notice is not in the local database.**",
            "",
        ]
    lines += [
        "Signals are advisory. A shortlist still needs human review of the cited documents;",
        "this benchmark does not make legal or eligibility determinations.",
        "",
        "| Kind | Case | Notice | Expected decision | Actual | Score | Result |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in report["checks"]:
        expected = row["expected"].get("decision", "—") if row["expected"] else "—"
        actual = row["actual"].get("decision", "—") if row["actual"] else "—"
        lines.append(
            f"| {row['kind']} | {row['id']} | {row['tender_id']} | {expected} | "
            f"{actual} | {row['score'] if row['score'] is not None else '—'} | {row['outcome']} |"
        )
    lines.append("")
    for row in report["checks"]:
        if row["outcome"] == "correct":
            continue
        lines += [
            f"## {row['id']} — {row['tender_id']}",
            "",
            f"Result: **{row['outcome']}**",
            "",
        ]
        for failure in row["failures"]:
            lines.append(f"- {failure}")
        if row["actual"]:
            signals = ", ".join(f"{name} {status}" for name, status in row["actual"]["signals"].items())
            lines += ["", f"Signals: {signals}."]
        lines.append("")
    return "\n".join(lines)


def main():
    """CLI: run labelled matching checks against the local database."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path("benchmarks/matching.json"))
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR / "benchmarks")
    parser.add_argument("--today", help="Override the screening date for every check (YYYY-MM-DD)")
    args = parser.parse_args()
    try:
        benchmark = load_benchmark(args.cases)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))

    with database(initialize=True) as db:
        rows, aggregate = evaluate(benchmark, db, today=args.today)
    report = {
        "profiles": sorted(benchmark["profiles"]),
        "summary": totals(rows),
        "aggregate": aggregate,
        "checks": rows,
    }
    folder = args.output_dir
    folder.mkdir(parents=True, exist_ok=True)
    text = markdown(report)
    (folder / "matching.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    output = folder / "matching.md"
    output.write_text(text, encoding="utf-8")
    print(text.split("| Kind |")[0])
    print("Full comparisons in", output)
    if not report["summary"]["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
