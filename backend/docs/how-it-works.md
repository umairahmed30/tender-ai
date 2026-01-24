# How it works

```text
TED ───────────► ted ───────┐
ANAC ──────────► anac ──────┤
Buyers' websites ► collector ├─► SQLite + data/docs ─► documents ─► extraction
Files you add ──────────────┘                        (numbered     (dates, amounts,
                                                      pages)        rules)
                                                                        │
                                      matching · rag · services ◄───────┘
                                                 │
             browser ◄── Next.js (port 3000) ◄── API (port 8000)
```

1. **Notices.** `ted/fetch_notices.py` saves new notices. `ted/notice_details.py` keeps the official
   deadline, value and earlier versions up to date. `anac/notices.py` adds the tenders that TED does not
   have, in the same form.
2. **Documents.** `collector/batch.py` chooses the buyers to visit, five websites at once.
   `collector/crawler.py` reads one buyer's pages and saves the likely files. Details are in
   [collecting.md](collecting.md).
3. **Pages.** `documents/document_text.py` gives numbered pages. Pages without text are read with OCR.
4. **Facts.** `extraction/extract.py` finds dates, values and CPV codes, and `requirements.py` finds
   turnover, similar work, registers, certificates and penalties. Each keeps its file, page and quotation.
5. **Matching.** `matching/engine.py` gives each tender a score from 0 to 100: services 35, CPV 30,
   turnover 15, region 10, deadline 5, eligibility 5.
6. **Questions.** `rag/` searches the pages by meaning and by words, then quotes the best passage. Weak
   evidence gives a refusal.
7. **Daily update.** `services/daily_update.py` runs steps 1 to 4 for everything new. A step that fails
   does not stop the others.

## Rules that matter

- A value without a page and quotation is not shown.
- Matching can say `shortlist`, `review`, `reject`, `outside_region`, `ineligible` or `expired`. Only one
  exact wording of the "best three of five years" turnover clause can make a tender `ineligible`. Every
  other rule only adds a warning.
- **Key facts** compare the deadline, value and CPV code in the documents with the official notice. A
  difference stays marked until a person records the buyer's answer or says that we read it wrongly.
- **Checks** belong to the exact words of a document. When the buyer changes them, a new check is needed.
- **History** entries cannot be changed or deleted, not even by the program.
- OCR can misread a digit. Values from scans are always marked for review.

## Where to change what

Paths are inside `backend/tender_ai/`, unless they start with `frontend/`.

| To change | Start here |
| --- | --- |
| Notices and deadlines | `ted/notice_details.py`, `database/notices.py` |
| Tenders from ANAC, its words as codes | `anac/notices.py`, `anac/codes.py` |
| The short text file of a notice | `database/notice_summary.py` |
| Which buyers are visited, and when | `collector/batch.py`, `services/daily_update.py` |
| How a website is read | `collector/crawler.py`, `collector/portals/` |
| Finding a tender from a portal's start page | `collector/start_pages.py`, `title_match.py` |
| Which files are saved | `collector/file_choice.py` |
| Files added by hand | `collector/by_hand.py`, `services/reading.py` |
| Why documents are missing | `collector/outcomes.py`, `services/missing.py` |
| Reading PDFs and scans | `documents/document_text.py` |
| Dates, values and codes | `extraction/extract.py`, `deadlines.py`, `tables.py` |
| Requirements and penalties | `extraction/requirements.py` |
| Matching | `matching/engine.py`, `services.py`, `turnover.py`, `eligibility.py` |
| How the winner is chosen, and the lots | `extraction/award.py`, `lots.py` |
| Past winners, prices and early notices | `anac/market.py` reads them, `services/market.py` counts |
| What a bid still needs (Bid check) | `services/readiness.py` |
| Company certificates and past contracts, and each rule compared with them | `matching/records.py`, `requirement_checks.py` |
| Kinds of work in the company form | `api/catalogue.json` |
| Saved companies and their news | `services/alerts.py` |
| Home page | `api/routes/today.py`, `frontend/app/page.tsx`, `components/today/` |
| Requests to TED, and trying again | `ted/client.py` |
| Checklist of a bid, suggested tasks | `services/tasks.py`, `frontend/components/bids/checklist.tsx` |
| Short summary and the page to print | `frontend/lib/summary.ts`, `components/tenders/in-short.tsx`, `app/tenders/[id]/report/` |
| Reminders, hidden tenders, kept searches | `services/reminders.py`, `hidden.py`, `searches.py` |
| Conflicts and checks in the list | `services/marks.py` |
| Deadline for a calendar | `frontend/lib/calendar.ts` |
| Results kept in memory for speed | `database/kept.py`. Callers must not change what they get |
| Match score in the tender list | `services/fit.py` |
| Filters of the tender list | `api/routes/tenders.py`, `frontend/lib/ranges.ts`, `components/tenders/filters.tsx` |
| Bids, checks, conflicts, history | `services/bids.py`, `checks.py`, `findings.py`, `activity.py` |
| Questions | `rag/query.py`, `semantic_search.py`, `answer.py` |
| API | `api/routes/`, one file for each subject, and `api/models.py` |
| Web pages | `frontend/app/`, `frontend/components/` |
| Wording and logic of the web app | `frontend/lib/` |
| Colors, layout and motion | `frontend/app/globals.css` |

## Data

| Path in `backend/data/` | Content |
| --- | --- |
| `tenders.db` | Notices, page text, search index, bids, checks and history |
| `docs/<tender-id>/` | Buyer files and lists of attachments |
| `backups/` | The last three daily copies of the database |
| `raw/`, `batches/` | Original answers of TED and ANAC, and collection reports |
| `models/` | The local AI model |
| `benchmarks/`, `extractions/`, `hybrid/` | Reports |
| `refresh.log` | Output of updates started from the web app |

The database stores paths such as `data/docs/…`, so run every command from the `backend` folder.

## Try one document

`extract` reads files without the web app and writes a report and a checklist:

```bash
.venv/bin/python tender.py extract tests/files/demo.txt --no-ai
.venv/bin/python tender.py match --profile examples/company.json
```

## Words

| Term | Meaning |
| --- | --- |
| **TED** | Tenders Electronic Daily, the EU procurement journal |
| **ANAC** | The Italian anti-corruption authority. It keeps the national register of tenders |
| **Bando** | The notice that a tender exists |
| **Disciplinare** | The bidding rules, usually the most useful document |
| **Capitolato** | The technical and contract terms, often with the penalties |
| **Stazione appaltante** | The public body running the tender |
| **CPV** | EU code for the kind of work |
| **CIG** | Italian identification code of a tender |
| **NUTS** | EU code for a region |
| **Fatturato** | Company turnover, used in eligibility rules |
