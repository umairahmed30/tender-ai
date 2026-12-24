"""Run labelled question/answer checks over indexed tender documents.

Each case names the tender, the question, the facts the answer must contain and
one or more acceptable page citations. The evaluator reports answer, citation
and refusal accuracy separately so a fluent answer with a weak citation cannot
hide behind a single score. Extractive answers are evidence excerpts; they are
not legal advice.
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from tender_ai.core.config import DATA_DIR
from tender_ai.database.connection import database
from tender_ai.rag.answer import DEFAULT_MIN_SCORE, answer_question
from tender_ai.rag.semantic_search import build_index


def normalize(text):
    """Casefold, normalize date separators and percentages, collapse spaces."""
    value = str(text or "").casefold()
    value = re.sub(r"\s*%\s*", "%", value)
    value = re.sub(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})\b", r"\1/\2/\3", value)
    return " ".join(value.split())


def load_cases(path):
    """Load and validate the labelled QA cases."""
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("Provide a nonempty list of QA cases")
    seen = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Every QA case must be an object")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise ValueError("Every QA case needs a unique id")
        seen.add(case_id)
        if not isinstance(case.get("tender_id"), str) or not case["tender_id"].strip():
            raise ValueError(f"Case {case_id} needs a tender_id")
        if not isinstance(case.get("question"), str) or not case["question"].strip():
            raise ValueError(f"Case {case_id} needs a question")
        contains = case.get("contains") or []
        if not isinstance(contains, list) or not all(
            isinstance(value, str) and value.strip() for value in contains
        ):
            raise ValueError(f"Case {case_id} contains must be a list of strings")
        sources = case.get("sources") or []
        if not isinstance(sources, list):
            raise ValueError(f"Case {case_id} sources must be a list")
        for source in sources:
            if (
                not isinstance(source, dict)
                or not isinstance(source.get("file_contains"), str)
                or not source["file_contains"].strip()
                or type(source.get("page")) is not int
                or source["page"] < 1
            ):
                raise ValueError(f"Case {case_id} sources need file_contains and a page")
        expect_refusal = bool(case.get("expect_refusal", False))
        if not contains and not sources and not expect_refusal:
            raise ValueError(f"Case {case_id} needs a fact, a source or expect_refusal")
    return cases


def has_pages(db, tender_id):
    """Return whether cached page text exists for a tender."""
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "document_pages" not in tables:
        return False
    count = db.execute("SELECT COUNT(*) FROM document_pages WHERE tender_id = ?", (tender_id,)).fetchone()[0]
    return count > 0


def source_match(citations, expected_sources):
    """Return whether any citation matches one acceptable file/page pair."""
    if not expected_sources:
        return True
    for citation in citations:
        name = Path(str(citation.get("source") or "")).name.casefold()
        page = citation.get("page")
        for source in expected_sources:
            if source["file_contains"].casefold() in name and source["page"] == page:
                return True
    return False


def score_answer(case, result):
    """Compare one answer with its labelled facts and citations."""
    answer = result["answer"]
    normalized = normalize(answer)
    missing = [value for value in case.get("contains") or [] if normalize(value) not in normalized]
    keyword_ok = not missing
    citations = result.get("citations") or []
    refused = result.get("mode") == "refusal"
    expect_refusal = bool(case.get("expect_refusal", False))
    refusal_ok = refused if expect_refusal else not refused
    if expect_refusal:
        citation_ok = not citations
    else:
        citation_ok = bool(citations) and source_match(citations, case.get("sources") or [])
    outcome = "correct" if refusal_ok and keyword_ok and citation_ok else "wrong"
    return {
        "answer": answer,
        "mode": result.get("mode"),
        "top_score": result.get("top_score"),
        "citations": citations,
        "missing": missing,
        "keyword_ok": keyword_ok,
        "citation_ok": citation_ok,
        "refusal_ok": refusal_ok,
        "outcome": outcome,
    }


def skipped_row(case, reason):
    """Build a skipped row when a tender has no local pages."""
    return {
        "id": case["id"],
        "tender_id": case["tender_id"],
        "question": case["question"],
        "contains": case.get("contains") or [],
        "sources": case.get("sources") or [],
        "expect_refusal": bool(case.get("expect_refusal", False)),
        "note": case.get("note"),
        "answer": "",
        "mode": "skipped",
        "top_score": None,
        "citations": [],
        "missing": case.get("contains") or [],
        "keyword_ok": False,
        "citation_ok": False,
        "refusal_ok": False,
        "outcome": "skipped",
        "reason": reason,
    }


def evaluate(cases, db, encoder, *, top_k=10, min_score=DEFAULT_MIN_SCORE, use_llm=False, refresh=False):
    """Index each tender once, answer every case and return report rows."""
    by_tender = {}
    for case in cases:
        by_tender.setdefault(case["tender_id"], []).append(case)

    skipped = {}
    for tender_id in by_tender:
        row = db.execute("SELECT 1 FROM tenders WHERE tender_id = ?", (tender_id,)).fetchone()
        if not row:
            skipped[tender_id] = "Tender not found in the local database"
            continue
        if not has_pages(db, tender_id):
            skipped[tender_id] = "No extracted document pages for this tender"
            continue
        build_index(db, tender_id, encoder, refresh=refresh)
        # Commit per tender so building an index does not hold a write lock while answering.
        db.commit()

    rows = []
    for case in cases:
        tender_id = case["tender_id"]
        if tender_id in skipped:
            rows.append(skipped_row(case, skipped[tender_id]))
            continue
        result = answer_question(
            db,
            case["question"],
            encoder,
            tender_id=tender_id,
            top_k=top_k,
            min_score=min_score,
            use_llm=use_llm,
        )
        row = {
            "id": case["id"],
            "tender_id": tender_id,
            "question": case["question"],
            "contains": case.get("contains") or [],
            "sources": case.get("sources") or [],
            "expect_refusal": bool(case.get("expect_refusal", False)),
            "note": case.get("note"),
        }
        row.update(score_answer(case, result))
        rows.append(row)
    return rows, skipped


def totals(rows):
    """Compute overall and per-behaviour accuracy, excluding skipped cases."""
    scored = [row for row in rows if row["outcome"] != "skipped"]
    keywords = [row for row in scored if row.get("contains")]
    citations = [row for row in scored if not row.get("expect_refusal")]
    refusals = [row for row in scored if row.get("expect_refusal")]
    return {
        "correct": sum(row["outcome"] == "correct" for row in scored),
        "total": len(scored),
        "skipped": sum(row["outcome"] == "skipped" for row in rows),
        "keyword_correct": sum(row["keyword_ok"] for row in keywords),
        "keyword_total": len(keywords),
        "citation_correct": sum(row["citation_ok"] for row in citations),
        "citation_total": len(citations),
        "refusal_correct": sum(row["refusal_ok"] for row in refusals),
        "refusal_total": len(refusals),
        "outcomes": dict(Counter(row["outcome"] for row in rows)),
    }


def ratio(n, total):
    """Format a count as a ratio and percentage."""
    return f"{n}/{total} ({n / total:.1%})" if total else "no checks"


def markdown(report):
    """Render a compact accuracy summary followed by each question."""
    stats = report["summary"]
    lines = [
        "# RAG benchmark",
        "",
        f"**Correct answers with citations — {ratio(stats['correct'], stats['total'])}**",
        "",
        f"Fact accuracy — {ratio(stats['keyword_correct'], stats['keyword_total'])} · "
        f"citation accuracy — {ratio(stats['citation_correct'], stats['citation_total'])} · "
        f"refusal accuracy — {ratio(stats['refusal_correct'], stats['refusal_total'])}",
        "",
        f"Mode: {report['mode']} · top passages: {report['top_k']}",
        "",
        "Answers are extractive evidence excerpts unless an optional LLM is configured.",
        "A human must review the cited pages before relying on any answer; this is not legal advice.",
        "",
    ]
    if report["skipped"]:
        lines += ["**Skipped tenders**", ""]
        for tender_id, reason in sorted(report["skipped"].items()):
            lines.append(f"- `{tender_id}` — {reason}")
        lines.append("")
    by_tender = {}
    for row in report["checks"]:
        by_tender.setdefault(row["tender_id"], []).append(row)
    lines += [
        "| Tender | Correct | Facts | Citations | Refusals |",
        "|---|---|---|---|---|",
    ]
    for tender_id, rows in sorted(by_tender.items()):
        scored = [row for row in rows if row["outcome"] != "skipped"]
        facts = [row for row in scored if row["contains"]]
        cites = [row for row in scored if not row["expect_refusal"]]
        refs = [row for row in scored if row["expect_refusal"]]
        lines.append(
            f"| `{tender_id}` | {ratio(sum(row['outcome'] == 'correct' for row in scored), len(scored))} | "
            f"{ratio(sum(row['keyword_ok'] for row in facts), len(facts))} | "
            f"{ratio(sum(row['citation_ok'] for row in cites), len(cites))} | "
            f"{ratio(sum(row['refusal_ok'] for row in refs), len(refs))} |"
        )
    lines.append("")
    for row in report["checks"]:
        lines += [
            f"## {row['id']} — {row['tender_id']}",
            "",
            f"**{row['question']}**",
            "",
            f"Result: **{row['outcome']}** · mode {row['mode']} · top score {row['top_score']}",
            "",
        ]
        if row["contains"]:
            lines.append(f"Expected facts: {', '.join(row['contains'])}.")
        if row["sources"]:
            labels = ", ".join(f"{source['file_contains']} p. {source['page']}" for source in row["sources"])
            lines.append(f"Acceptable citations: {labels}.")
        if row["expect_refusal"]:
            lines.append("Expected an explicit refusal.")
        if row["missing"]:
            lines.append(f"Missing facts: {', '.join(row['missing'])}.")
        if row["citations"]:
            lines.append(
                "Cited: " + "; ".join(citation.get("label", "") for citation in row["citations"]) + "."
            )
        if row["note"]:
            lines.append(f"Note: {row['note']}")
        lines += ["", f"> {row['answer'][:700]}", ""]
    return "\n".join(lines)


def main():
    """CLI: answer labelled questions and write a QA benchmark report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path("benchmarks/qa.json"))
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR / "benchmarks")
    parser.add_argument("--top", type=int, default=10, help="Passages to retrieve per question")
    parser.add_argument("--min-score", type=float, default=DEFAULT_MIN_SCORE)
    parser.add_argument("--llm", action="store_true", help="Use an optional OpenAI-compatible endpoint")
    parser.add_argument("--refresh", action="store_true", help="Rebuild stored page embeddings")
    args = parser.parse_args()
    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))

    try:
        from tender_ai.ai.semantic import encoder
    except ImportError as exc:  # pragma: no cover - dependency is installed in the venv
        parser.exit(1, f"Local AI dependencies unavailable ({exc}). Run `src/tender.py setup-ai`.\n")
    try:
        local_encoder = encoder()
    except (FileNotFoundError, OSError, RuntimeError) as exc:
        parser.exit(1, f"Local AI model unavailable ({exc}). Run `src/tender.py setup-ai`.\n")

    with database(initialize=True) as db:
        rows, skipped = evaluate(
            cases,
            db,
            local_encoder,
            top_k=args.top,
            min_score=args.min_score,
            use_llm=args.llm,
            refresh=args.refresh,
        )
    report = {
        "mode": "llm-requested" if args.llm else "extractive",
        "top_k": args.top,
        "summary": totals(rows),
        "skipped": skipped,
        "checks": rows,
    }
    folder = args.output_dir
    folder.mkdir(parents=True, exist_ok=True)
    text = markdown(report)
    (folder / "rag.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    output = folder / "rag.md"
    output.write_text(text, encoding="utf-8")
    print(text.split("## ")[0])
    print("Full answers in", output)
    if not report["summary"]["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
