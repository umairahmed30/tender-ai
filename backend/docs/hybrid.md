# Hybrid extraction: rules and an LLM

The rules (regular expressions, tables, OCR) stay as they are. An LLM reads the most relevant
pages a second time. Code checks every LLM answer against the page, and a person looks at
every difference.

**The app still shows the results of the rules.** Nothing on the website or in the matching uses
the LLM until the comparison below shows that it helps.

## Steps

| Step | Code in `tender_ai/hybrid/` | What it does |
| --- | --- | --- |
| 1. Rules | `rules.py` | Calls the existing extractor and changes nothing in it |
| 2. Pages | `pages.py` | Ranks pages with `paraphrase-multilingual-MiniLM-L12-v2` and usual Italian wording. Up to 8 pages for each group of fields |
| 3. LLM | `client.py`, `schema.py` | Three calls for each tender. Every fact has exactly `requirement_type`, `value`, `unit`, `exact_quote`, `page` |
| 4. Check | `validate.py` | Rejects a fact unless the quote stands on the cited page and contains the value with its unit |
| 5. Compare | `merge.py` | Marks each field, see below |
| 6. Record | `pipeline.py` | Saves everything in `data/hybrid/tenders/<ID>.json` |

| Status | Value shown | For a person to check |
| --- | --- | --- |
| `agree` | the common value | no |
| `disagree` | the rules' value, or a later rules candidate that the LLM confirms | yes |
| `rules_only`, `llm_only` | the only value found | yes |
| `llm_failed` | the rules' value | yes |
| `not_found` | nothing | no |

The record holds the pages chosen and why, the full answer of the model, every rejected fact with
the reason, the model name and the versions of the rules and the prompt.

Fields: `deadline`, `contract_value`, `cpv`, `turnover`, `similar_work`, `penalty_rate`, `penalty_cap`.

## Settings

Any service with an OpenAI-compatible `/chat/completions` address works. Put the key in `.env` in
the `backend` folder. Git ignores this file. Never paste a key into a chat or a commit.

```
TENDER_LLM_API_KEY=your-key
TENDER_LLM_MODEL=model-name
TENDER_LLM_BASE_URL=https://api.openai.com/v1
```

The chosen pages are sent to that service. They come from public tender documents.

## Commands

```bash
# Rules only. Free, needs no key
.venv/bin/python tender.py benchmark-hybrid --baseline
# A cheap trial with three tenders, then all of them
.venv/bin/python tender.py benchmark-hybrid --limit 3
.venv/bin/python tender.py benchmark-hybrid
# One tender
.venv/bin/python tender.py hybrid 886627-2026
```

Answers are kept in `data/hybrid/answers/`, so running a command again costs nothing until the
model, the prompt or the pages change. All 50 tenders are about 0.9 million tokens to read.

Reports are saved as `baseline.md` or `comparison.md` in `data/benchmarks/hybrid/`.

## How the comparison works

- The same 50 tenders and the same scorer are used for the rules, the LLM alone and the hybrid result.
- The main number uses only the 33 tenders in `unseen`, `new` and `fresh`, which were never used to
  write rules. `900905-2026` is a second publication of `860787-2026` and is left out.
- For the deadline, value and CPV code only the first answer counts. For the other fields any
  value shown counts, so the report also lists how many values each system shows.
- The report counts what the hybrid fixed and what it broke. A sign test over tenders says
  whether that could be chance. Without an LLM run, or with failed calls, it makes no claim.

## Baseline on 28 December 2026

Rules only, no LLM. Labels are still drafts.

| Field | 33 tenders never used for rules |
| --- | --- |
| Deadline | 17/18 (94%) |
| Contract value | **19/32 (59%)** |
| CPV code | 25/30 (83%) |
| Minimum turnover | 28/29 (97%) |
| Similar contracts | 24/28 (86%) |
| Penalty for delay | 14/19 (74%) |
| Limit on penalties | 20/20 (100%) |
| **All** | **147/176 (84%)**, 95% range 77% to 88% |
| Correctly left blank | 54/54 |

This measures reading the buyer's documents. The website takes the value and CPV code from the
official TED notice when it has them, so users see fewer of these mistakes.

With the Italian wording alone, the page that proves the answer was chosen for 247 of 260 facts
(95%). The figure with the multilingual model is printed by the first command.

## Limits

- The LLM result has **not been measured yet**.
- An AI model (Claude) wrote the answer key, and a person has not checked it. Use a model from
  another company for the comparison, or check the key first. Otherwise both may share mistakes.
- The same author read these documents for the key before choosing the wording in `pages.py`, so
  the 95% for page choice may be a little too good.
- An exact quote proves that the text exists. It does not prove that it is the right rule, for
  example the value of one lot instead of the whole tender.
