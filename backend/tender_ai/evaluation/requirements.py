"""Score eligibility and penalty extraction against labelled tenders.

A label is ["value", page], or null when the saved documents state nothing.
Values: an amount in euros, "x2" for a multiple of the contract value, "none"
when the buyer writes that nothing is required, "2 contracts", a penalty such as
"1.5‰", "0.1%" or "€250", or "stated" for a rule without a comparable figure.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from tender_ai.database.connection import database
from tender_ai.evaluation.label_check import progress, scored
from tender_ai.extraction.requirements import find_requirements

FIELDS = ("turnover", "similar_work", "penalty_rate", "penalty_cap")


def answers(item):
    """List every label that this extracted clause would satisfy."""
    result = {"stated", *item.get("amounts", ())}
    if item.get("value"):
        result.add(item["value"])
    if item.get("share"):
        result.add(f"x{item['share']}")
    if item.get("none"):
        return {"none"}
    for note in item.get("notes", ()):
        if note.startswith("at least "):
            result.add(note.removeprefix("at least ").replace("contract(s)", "contracts"))
    return result


def score(label, items):
    """Compare one label with all clauses of that kind."""
    if label is None:
        return "unexpected" if items else "correct absence"
    if not items:
        return "missing"
    value, page = label
    # "266000 or x1" accepts either form when the documents print both.
    accepted = set(value.split(" or "))
    pages = [item["page"] for item in items if accepted & answers(item)]
    if not pages:
        return "wrong"
    # A clause can run over to the next page.
    return "correct" if any(abs(found - page) <= 1 for found in pages) else "correct, other page"


def evaluate(cases, db):
    """Compare the rules found in each tender with the answer key. Returns the rows and the tenders without pages."""
    rows, skipped = [], []
    for case in cases:
        tender_id = case["tender_id"]
        pages = db.execute(
            "SELECT path, page, text FROM document_pages WHERE tender_id=? ORDER BY path, page", (tender_id,)
        ).fetchall()
        if not pages:
            skipped.append(tender_id)
            continue
        found = find_requirements(pages)
        for field in FIELDS:
            if field not in case.get("requirements", {}) or not scored(case, field):
                continue
            items = [item for item in found if item["kind"] == field]
            label = case["requirements"][field]
            rows.append(
                dict(
                    tender_id=tender_id,
                    field=field,
                    expected=label[0] if label else None,
                    actual=sorted(set().union(*(answers(item) for item in items)) - {"stated"}),
                    outcome=score(label, items),
                )
            )
    return rows, skipped


def summary(rows):
    """Count stated values and absences separately, so empty documents do not flatter the result."""
    stated = [row for row in rows if row["expected"] is not None]
    absent = [row for row in rows if row["expected"] is None]
    return dict(
        found=sum(row["outcome"].startswith("correct") for row in stated),
        stated=len(stated),
        left_blank=sum(row["outcome"] == "correct absence" for row in absent),
        absent=len(absent),
        outcomes=dict(Counter(row["outcome"] for row in rows)),
    )


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--cases", type=Path, default=Path("benchmarks/labels/tune.json"))
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    with database(read_only=True) as db:
        rows, skipped = evaluate(cases, db)
    for row in rows:
        if not row["outcome"].startswith("correct"):
            print(f"{row['tender_id']} {row['field']}: {row['outcome']}")
            print(f"  expected {row['expected']}, found {', '.join(row['actual']) or 'nothing'}")
    result = summary(rows)
    print(f"Stated values found: {result['found']}/{result['stated']}")
    print(f"Correctly left blank: {result['left_blank']}/{result['absent']}")
    print(progress(cases))
    if skipped:
        print("Not indexed:", ", ".join(skipped))
