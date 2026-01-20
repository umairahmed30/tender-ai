# Labeling guide

The answer key: 50 different tenders (and one published twice), 389 labels. 293 state a value and
have the exact Italian quote, its file and page and an English translation. In the other 96 the documents
say nothing.

| File | Tenders | Use |
| --- | --- | --- |
| `unseen.json` | 14 | Never used to write rules. Report only |
| `new.json` | 8 | Picked at random on 28 December 2026 from tenders that got documents that day. Report only |
| `fresh.json` | 12 | Never used to write rules. Report only |
| `heldout.json` | 11 | Was read during an audit, so no longer independent |
| `tune.json` | 6 | Used to write rules |

The first two sets of labels, one main document each:

- `tune.json`: 6 tenders. Look at these results as often as you like while changing rules or prompts.
- `heldout.json`: 11 tenders. Run these only to report a result. Never change a rule or prompt because of what you see here.

Together with the 15 tenders already used in the other benchmarks, this makes 32.

**Status: draft.** Claude filled in all labels, quotes and translations by reading the documents, without using
the project's extractor. A script checked that every quote stands on its page and contains the value.
A person has to check it. Start the app and open http://127.0.0.1:3000/labels. It shows one label at a time next
to the page that should prove it. Start with `unseen.json`, then `fresh.json`.
Correct from the PDF, not from the extractor's output, or you will copy its mistakes.
Until then, do not call these hand-labeled, and be careful with scores for a Claude-based extractor,
because the same kind of model would have written both the answers and the answer key.

Each answer is saved in the label file under `checks`:

| `result` | Meaning |
| --- | --- |
| `correct` | The draft is right |
| `corrected` | The draft was wrong. The label now holds the right value and `draft` the old one |
| `unsure` | Could not be decided. This label is left out of the scores |

A tender becomes `"status": "checked"` when all of its labels are answered. The benchmarks print how many labels a
person has checked.

## Quotes and translations

| Key | Meaning |
| --- | --- |
| `quotes` | Exact Italian text of the page. Line breaks and bullets are left out |
| `quotes_en` | English translation, for team members who do not read Italian |
| `files` | The document that holds the quote |
| `unclear` | Why a native Italian speaker should check this one. 20 labels have it, listed at the bottom of `/labels` |
| `later` | A value that a newer document changed. It counts for the whole tender, `expected` for one file |
| `same_as` | The same tender, published again. It is not counted twice |

Changes to older drafts on 28 December 2026:

- `895268-2026`: turnover and similar work were blank, because its main document arrived later. Both are filled in now.
- `896073-2026`: the penalty also accepts 0.8‰, which the document prints for delays.
- `890409-2026`: the penalty for delay is €250 per day. €100 was the penalty for missing staff and is still accepted.
- `862049-2026`: the turnover rule is on page 15, not 14. A later notice moved the deadline to 15 December 2026.
- `900905-2026` is a second publication of `860787-2026` with the same files, so `benchmark-hybrid` leaves it out.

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
.venv/bin/python tender.py benchmark-requirements --cases benchmarks/labels/tune.json
```

Results on 24 December 2026:

| Set | Version | Stated values found | Correctly left blank |
| --- | --- | --- | --- |
| `tune.json` | current | 16/16 | 8/8 |
| `heldout.json` | first run, rules frozen beforehand | 24/30 | 12/14 |
| `heldout.json` | after the audit | 26/30 | 14/14 |
| `fresh.json` | first run, never seen by the rules | 27/33 | 15/15 |

Results on 28 December 2026, after improving the rules on 62 other tenders:

| Set | Version | Stated values found | Correctly left blank |
| --- | --- | --- | --- |
| `tune.json` | current | 16/16 | 8/8 |
| `heldout.json` | current | 27/30 | 14/14 |
| `fresh.json` | current, still not used for changes | 28/33 | 15/15 |
| `unseen.json` | previous rules | 34/38 | 18/18 |
| `unseen.json` | current, first run | **36/38** | **18/18** |

**The fair estimate is about 90%:** 64 of 71 stated values in `fresh.json` and `unseen.json` together.
With so few tenders, the true figure could easily be several points lower or higher.

With the 8 tenders of `new.json` and the corrected drafts, the current rules find **87 of 97** stated values (90%)
in `unseen` (38/40), `new` (21/24) and `fresh` (28/33), and leave 39 of 39 blank. The baseline with the deadline,
value and CPV code is in [docs/hybrid.md](../../docs/hybrid.md).

`unseen.json` holds 14 tenders picked at random from the 76 with documents and in no other set. They were
picked before any rule changed, and labelled after the rules were frozen and before they were run. Of the
74 clauses shown for them, 1 was wrong: a fee for leaving the contract, listed as a penalty.
One tender in it has only a technical annex saved, so all four of its labels are blank.

`fresh.json` holds 12 tenders picked at random from the 34
with documents added on 24 December. The answers were written before the rules were run. Of the 56 clauses shown for
these tenders, 4 were wrong in the first run. Do not change rules because of misses in `fresh.json`, `new.json` or `unseen.json`;
use newer tenders for that.

About the older held-out set: The audit read the held-out output and fixed
errors seen there, so the later result is no longer independent. Two of the extra matches are label corrections, not better
rules: for `862049` and `867268` the documents print the amount and also describe it, so both forms now count.

The audit also read all 69 clauses found in the held-out tenders in the first run: 6 were wrong.

The scorer looks for the value among all clauses found, so it does not count extra wrong clauses beside a right one.

## Limits

- The project's earlier field and deadline audits covered every tender here except `861444-2026`. The current rules may have been adjusted after seeing them, so `heldout.json` is a fair test for new LLM work but may flatter the existing rules. A clean comparison needs newly collected tenders.
- All 17 main files are PDFs with a text layer. They do not test scans.
- Left out: `866199-2026`, `867049-2026` and `868109-2026`, because no main tender instructions are saved for them.
