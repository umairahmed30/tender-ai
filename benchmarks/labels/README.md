# Labeling guide

17 tenders to label by hand, one main document each.

- `tune.json`: 6 tenders. Look at these results as often as you like while changing rules or prompts.
- `heldout.json`: 11 tenders. Run these only to report a result. Never change a rule or prompt because of what you see here.

Together with the 15 tenders already used in the other benchmarks, this makes 32.

**Status: draft.** Claude filled in `expected` by reading the PDFs, without using the project's extractor.
A person has not checked it yet. For each tender, open the PDF at the page given, compare it with `quotes`,
then change `"status": "draft"` to `"checked"`. Start with the notes marked `CHECK`.
Correct from the PDF, not from the extractor's output, or you will copy its mistakes.
Until then, do not call these hand-labeled, and be careful with scores for a Claude-based extractor,
because the same kind of model would have written both the answers and the answer key.

## Format of `expected`

Each label is `["value", page]`. Everything comes from the PDF named in `file`.

| Field | Format | Example |
| --- | --- | --- |
| `deadline` | `YYYY-MM-DD HH:MM`, for submitting bids (not questions or opening) | `["2027-01-11 12:00", 18]` |
| `contract_value` | euros, dot for decimals, no thousands separator | `["695250.01", 7]` |
| `cpv` | the main code, as printed | `["79620000-6", 7]` |
| `duration` | number and Italian unit, as printed | `["48 mesi", 9]` |
| `guarantee` | bid guarantee (*garanzia provvisoria*) percentage only | `["2%", 16]` |

- **Page** is the PDF viewer's page number, counting from 1, not the number printed on the page.
- **Not in this file:** write `null` without quotes. Use it only after checking the whole document.
- **Unsure, or several lots with different values:** delete that line and explain in `notes`. It will not be scored.
- **Total value:** use the overall estimate the document states, including options if it does. Do not add up figures yourself.
- **Deadline changed by a later notice:** label the date in this file. The benchmark reads each file on its own.

## Format of `requirements`

These cover **all** saved buyer documents of the tender, not only `file`. Also a draft written by Claude.

| Field | Meaning | Examples |
| --- | --- | --- |
| `turnover` | minimum turnover | `["150000", 14]`, `["x2", 13]` for twice the contract value |
| `similar_work` | past contracts required | `["500000", 12]`, `["2 contracts", 13]` |
| `penalty_rate` | main penalty for delays | `["0.5–1.5‰", 8]`, `["0.1%", 22]`, `["€250", 14]` |
| `penalty_cap` | total limit on penalties | `["10%", 10]` |

- `"none"`: the buyer writes that nothing is required. `null`: the documents do not mention it.
- `"stated"`: there is a rule, but without an amount or a number of contracts.
- Leave out fines from integrity pacts and anti-mafia protocols.
- `"266000 or x1"`: either form is accepted, when the documents print both.
- For lots with different minimums, use any one of the amounts.

```bash
.venv/bin/python src/tender.py benchmark-requirements --cases benchmarks/labels/tune.json
```

Results on 24 December 2026:

| Set | Version | Stated values found | Correctly left blank |
| --- | --- | --- | --- |
| `tune.json` | current | 16/16 | 8/8 |
| `heldout.json` | first run, rules frozen beforehand | 24/30 | 12/14 |
| `heldout.json` | after the audit | 26/30 | 14/14 |
| `fresh.json` | current, never seen by the rules | **27/33** | **15/15** |

**`fresh.json` is the fair estimate: about 80% of stated values are found.** It holds 12 tenders picked at random from the 34
with documents added on 24 December. The answers were written before the rules were run. Of the 56 clauses shown for
these tenders, 4 were wrong. Do not change rules because of these misses; use newer tenders for that.

About the older held-out set: The audit read the held-out output and fixed
errors seen there, so the later result is no longer independent. Two of the extra matches are label corrections, not better
rules: for `862049` and `867268` the documents print the amount and also describe it, so both forms now count.

The audit also read all 69 clauses found in the held-out tenders in the first run: 6 were wrong.

The scorer looks for the value among all clauses found, so it does not count extra wrong clauses beside a right one.

## Run it

From the project root:

```bash
.venv/bin/python src/benchmark.py --no-ai --cases benchmarks/labels/tune.json --output-dir data/benchmarks/labels-tune
```

Keep `--output-dir`, because the default folder holds the existing reports.

## Limits

- The project's earlier field and deadline audits covered every tender here except `861444-2026`. The current rules may have been adjusted after seeing them, so `heldout.json` is a fair test for new LLM work but may flatter the existing rules. A clean comparison needs newly collected tenders.
- All 17 main files are PDFs with a text layer. They do not test scans.
- Left out: `866199-2026`, `867049-2026` and `868109-2026`, because no main tender instructions are saved for them.
