# Tender AI — Project Context

> Handoff document for developers and AI tools. It explains what the product is,
> what has been built, what is still missing, and where to start.
>
> Last updated: 24 December 2026.

## 1. What this is

Tender AI is a terminal-first assistant for **Italian public procurement**
(*gare d'appalto*). It helps a bidder:

1. discover relevant tender notices from TED (the EU public procurement journal);
2. find and download the buyer's actual bidding documents;
3. extract key facts with page-level citations;
4. compare those facts with a company profile;
5. ask questions about the saved documents and get cited answers.

The output is a draft, not legal advice. A person must verify every deadline,
amount and eligibility requirement before bidding. The product is deliberately
conservative: when evidence is missing or conflicting, it says so instead of
guessing.

## 2. The core slice

The project was scoped as five steps:

| Step | Goal | Status | Estimate |
| --- | --- | --- | --- |
| 1 | Ingest TED notices and collect buyer documents | Working, coverage still limited | ~75% |
| 2 | Extract tender facts with citations | Working end-to-end, needs broader validation | ~75% |
| 3 | Match tenders against a company profile | Working with explainable signals and benchmark | ~85% |
| 4 | Cross-lingual RAG Q&A with citations | Working with hybrid retrieval, cited extractive answers, optional LLM | ~80% |
| 5 | Evaluation suite | Extraction, matching and QA benchmarks plus 123 tests | ~85% |

All five steps of the core slice are built end-to-end, and a local HTTP API now
exposes the saved data, matching and cited QA. Remaining work is mainly broader
data coverage, larger validation samples, a web UI/worker queue/hosted storage
and release polish rather than missing core components.

## 3. Architecture

```text
TED API ──► ingestion ──► SQLite (tenders, document_pages)
                              │
Buyer portals ──► downloader ─┴──► data/docs/<tender-id>/
                                        │
                                        ▼
                              document_processing
                              (PDF text, OCR, Office, XML)
                                        │
                                        ▼
                     extraction (rules + local MiniLM ranking)
                                        │
                    ┌───────────────────┼───────────────────┐
                    ▼                   ▼                   ▼
              JSON report         Markdown checklist   verification status
                    │
                    ├──► matching engine ──► ranked signals, decisions, briefings
                    ├──► RAG (chunks + hybrid retrieval) ──► cited answers / refusal
                    └──► evaluation ──► extraction, matching and QA benchmarks
```

All commands are thin wrappers around the `tender_ai` package. The dispatcher
lives in `src/tender_ai/cli/`; `src/tender.py` is the unified entry point and
the older `src/*.py` scripts still work.

### Package map

| Package | Responsibility |
| --- | --- |
| `src/tender_ai/ingestion/` | Fetch Italian TED notices, save raw JSON, upsert SQLite, backfill CPV/place metadata |
| `src/tender_ai/downloader/` | Follow buyer links, select attachments, handle portals |
| `src/tender_ai/document_processing/` | Page-preserving text extraction, OCR, Office conversion |
| `src/tender_ai/extraction/` | Rules, deadlines, tables, verification, report building |
| `src/tender_ai/ai/` | Optional offline multilingual sentence encoder |
| `src/tender_ai/matching/` | Profile validation, services, CPV, region, deadline, turnover, eligibility signals |
| `src/tender_ai/rag/` | Chunking, hybrid semantic/lexical retrieval, cited extractive/LLM answers |
| `src/tender_ai/reports/` | Checklists, briefings, coverage and audit reports |
| `src/tender_ai/evaluation/` | Extraction, matching and QA benchmarks |
| `src/tender_ai/api/` | FastAPI endpoints, request/response models and server entry point |
| `src/tender_ai/database/` | SQLite connections, schema, page and chunk-index storage |
| `src/tender_ai/core/` | Paths, configuration, logging |
| `src/tender_ai/services/` | Refresh loop and operational retries |

## 4. What has been built

### 4.1 TED ingestion

- Fetches recent Italian contract notices from the TED Search API.
- Saves the raw response per run under `data/raw/ted/`.
- Upserts notices into SQLite by publication number (idempotent).
- Stores title, buyer, dates, links, CPV codes (`cpv_codes`) and place of
  performance (`place_of_performance`) needed downstream.
- `enrich` backfills CPV codes and place of performance from saved raw TED
  responses for existing databases (132 updated, 0 missing in the latest run).
- CLI: `ingest`, `enrich`.

### 4.2 Buyer-document collection

- Resolves generic buyer links to the specific tender page
  (`tender_directory.py`).
- Discovers public PDFs without crawling entire portals (`public_pdf.py`).
- Handles ASMECOMM/ARPA attachment tables and Sintel form submissions.
- Selects likely bidding files with a heuristic (`bid_files.py`) and extracts
  ZIP archives.
- Records attachment inventories and per-notice status in SQLite.
- Supports batch collection, retries and a daily refresh loop.
- CLI: `collect`, `download`, `refresh`, `check-documents`.

### 4.3 Document processing

- Reads PDF, DOC/DOCX, RTF, ODT, XLS/XLSX, ODS, XML, TXT, CSV, `.p7m` and images.
- Preserves page numbers so every extracted fact can cite a page.
- Uses embedded PDF text first; falls back to OCR for scans and image-only pages.
- Detects low-text pages that still contain a large scanned image and combines
  `text+ocr`.
- Flags OCR results for human review with a confidence value.

### 4.4 Extraction

Extracted fields: **deadline**, **contract value**, **CPV code**,
**eligibility**, **penalties**, plus guarantees and duration in the benchmark.

- Rule-based extractors handle Italian and English dates, euro amounts, CPV
  patterns and requirement/penalty clauses.
- Table-aware reading recovers CPV codes and totals from PDF layout.
- Deadlines are reconciled with saved TED dates; document evidence and TED
  evidence stay separate (`same_date`, `document_only`, `ted_only`, `review`,
  `missing`).
- Every candidate carries a source file, page, evidence passage and
  `citation_checked` flag.
- Optional local AI: a quantized multilingual MiniLM sentence encoder
  (`paraphrase-multilingual-MiniLM-L12-v2`) ranks passages for missed values.
  This is **not a generative LLM**; numbers still come from the source text and
  every AI suggestion is flagged for review.
- CLI: `extract`.

### 4.5 Verification and checklist

- `verification.py` labels each field **supported**, **needs review** or
  **missing**, with reasons (conflicting dates, OCR, multiple CPV codes,
  competing amounts, etc.).
- Eligibility and penalties are always sent to human review because their scope
  cannot be established automatically.
- `checklist.py` produces a source-linked Markdown bidding checklist.
- `check_fields.py` audits 33 tenders and writes `field_review.md` /
  `field_audit.json`; it fails if a cited passage cannot be found on the page.

### 4.6 Company matching

Matching is implemented in `matching/engine.py`, `matching/services.py`,
`matching/turnover.py`, `matching/eligibility.py` and `matching/cli.py`.

- Profiles are validated JSON files with `name`, `services` (service → search
  phrases), `annual_turnover_eur_ex_vat`, and optional `cpv_prefixes`, `regions`
  and `certifications`. Example: `profiles/example-staffing.json`.
- Six weighted signals produce a 0–100 score: services (35), CPV prefix (30),
  turnover (15), region (10), deadline (5) and eligibility (5).
- Decisions: `shortlist`, `review`, `reject`, `outside_region`, `ineligible`
  and `expired`. Each signal is `pass`, `fail`, `review`, `unknown` or
  `not_applicable`, with evidence entries (notice field and/or cited document
  page).
- CPV codes and place-of-performance NUTS values are read from saved TED
  metadata and mapped to Italian regions (including bilingual/traditional region
  names).
- Turnover is checked only against the narrow supported clause ("best three of
  five years, minimum turnover"); unsupported wording stays `unknown` for
  review, and conflicting clauses are flagged.
- Other eligibility clauses (registrations, certifications, past experience,
  etc.) are surfaced as advisory evidence and always require human review.
- `brief_tenders.py` renders the HTML briefing using the matching engine.
- CLI: `match --profile profiles/example-staffing.json [--today YYYY-MM-DD]
  [--format md|json] [--include-all] [--tender-id ID] [--limit N] [--index]`.
- Latest smoke check: `--today 2026-12-17` evaluates 132 notices and returns
  1 shortlist (`857524-2026`, score 98), 126 reject, 5 outside_region. A
  northern profile shortlists `867589-2026`; a low-turnover profile marks
  `857524-2026` ineligible; screening on `2027-03-01` marks it expired.

### 4.7 Retrieval / RAG

- `rag/chunking.py` splits page text into overlapping word chunks.
- `database/chunks.py` stores chunks and float32 embeddings in `page_chunks`,
  with per-tender model ID and page-list fingerprint in `chunk_index` so
  unchanged tenders are not re-embedded.
- `rag/semantic_search.py` builds the index from `document_pages` and performs
  hybrid ranking: multilingual MiniLM cosine similarity + weighted lexical
  expansion + topic hint bonus + subject anchor bonus. Embedding storage and
  cosine math are pure Python (`array` + `sum`), keeping tests runnable without
  numpy.
- `rag/query.py` detects procurement topics (deadline, clarification deadline,
  CPV, turnover, value, guarantee, penalties, duration, subject, etc.), expands
  English wording into Italian phrases/words, defines regex hints, avoid phrases
  for distractors and strong phrase anchors (subject/object, overall contract
  value, bid vs performance guarantee).
- `rag/answer.py` extracts sentence/table candidates, ranks them with the same
  encoder and lexical features, returns extractive quotations with
  `[filename, p. N]` citations, and refuses when evidence is weak or off-topic.
  `--llm` optionally calls an OpenAI-compatible endpoint (`TENDER_LLM_API_KEY`,
  `TENDER_LLM_MODEL`, `TENDER_LLM_BASE_URL`); answers without a valid retrieved
  file/page citation fall back to extractive mode.
- `rag/ask.py` extracts supported document pages on demand when missing,
  builds/reuses the chunk index and prints answer, citations, passages or JSON.
  `answer_tender()` is shared with the HTTP API. It accepts supported PDF,
  Office, XML, text and image files rather than PDFs only.
- `rag/index_tenders.py` prepares supported saved documents in a batch
  (`index --limit N [--tender-id ID] [--refresh] [--extract-only] [--json]`),
  reusing fingerprint/model checks, continuing past per-tender errors and
  committing after each tender so long batches stay resumable. `match --index`
  uses the same page-extraction path.
- CLI: `ask TENDER_ID "question" [--top N] [--min-score X] [--json] [--llm]
  [--refresh]`. Existing `search` remains available for phrase/topic lookup.
- QA benchmark covers seven tenders with current indexed pages (39 cases,
  including fresh `867589-2026` checks) and includes subject/object questions
  for several of them. Ambiguous unseen subject/object wording remains a known
  quality limitation.

### 4.8 Reporting

- `brief_tenders.py` — static HTML briefing with engine scores, decisions,
  signed evidence and shortlist.
- `check_documents.py` — coverage CSV by tender and common document type.
- `check_extraction.py` — compares extracted dates with TED dates and can
  re-inspect missing deadlines across all saved files.
- `check_fields.py` — field-level evidence audit.
- `checklist.py` — Markdown checklist for one tender.

### 4.9 Evaluation

- Extraction: `evaluation/benchmark.py` scores the first extracted answer
  against answer keys `benchmarks/cases.json` (27 labels) and
  `benchmarks/tables.json` (8 files). Latest development results: rules 24/27
  (88.9%), local AI 13/13 (100%), tables 13/13 (100%).
- Matching: `evaluation/matching.py` + `benchmarks/matching.json` validate
  labelled profile cases (decisions, signals, score bounds, evidence text) and
  aggregate expectations across the saved database. Latest result: **11/11
  (100%)**; database run evaluates 132 notices (1 shortlist, 126 reject,
  5 outside_region).
- QA: `evaluation/retrieval.py` + `benchmarks/qa.json` validate expected facts,
  accepted file/page citations and refusal behaviour over seven indexed tenders.
  Latest result: **39/39 correct (100%)**; facts 38/38, citations 38/38,
  refusal 1/1, extractive mode, top 10 passages.
- Benchmarks print Markdown and JSON reports, skip notices with missing local
  pages, and are small development samples rather than production accuracy.
- Test suite: **123 unit/integration tests** (currently passing locally).
- CI runs Ruff (`ruff check` and `ruff format --check`) and the offline test
  suite on Python 3.12 with only `requirements.txt` (no AI dependencies).

### 4.10 CLI, configuration, operations

- Unified CLI: `src/tender.py <command>`.
- Commands: `ingest`, `enrich`, `download`, `collect`, `refresh`, `setup-ai`,
  `extract`, `check-documents`, `check-extraction`, `check-fields`, `brief`,
  `search`, `ask`, `index`, `match`, `serve`, `benchmark`,
  `benchmark-matching`, `benchmark-rag`.
- Configuration via environment variables: `TENDER_DATA_DIR`,
  `TENDER_LOG_LEVEL`, `TENDER_OCR_ROOT`, plus optional LLM settings
  `TENDER_LLM_API_KEY`, `TENDER_LLM_MODEL`, `TENDER_LLM_BASE_URL` and API
  settings `TENDER_API_HOST`, `TENDER_API_PORT`, `TENDER_API_KEY`,
  `TENDER_CORS_ORIGINS` (see `.env.example`).
- Core install (`requirements.txt`) covers requests/Pillow plus FastAPI/Uvicorn
  and httpx for the API and its tests; optional AI extra (`requirements-ai.txt`)
  adds numpy/onnxruntime/tokenizers for embeddings and `ask`.
- SQLite schema additions: `tenders.cpv_codes`, `tenders.place_of_performance`,
  `document_pages`, `page_chunks`, `chunk_index` and `page_source_index`
  (auto-created on use).
- Logging goes to stderr; command output stays usable for pipes.
- Docs: `README.md`, `docs/architecture.md`, `docs/api.md`, `docs/ingestion.md`,
  `docs/extraction.md`, `CONTRIBUTING.md`.

### 4.11 HTTP API

- `api/app.py` creates a FastAPI application with `api/models.py` Pydantic
  schemas and `api/server.py` for `serve`.
- Endpoints: `GET /health`, `GET /tenders` (search/filter/paginate),
  `GET /tenders/{tender_id}` (documents and index coverage),
  `POST /match` (inline profile) and `POST /tenders/{tender_id}/questions`
  (cited answer/refusal). Interactive docs at `/docs`.
- Reuses `matching/engine.py`, `rag/ask.py` (`answer_tender`) and SQLite; no
  duplicate scoring or retrieval logic.
- Optional `TENDER_API_KEY` (`X-API-Key`, health exempt) and
  `TENDER_CORS_ORIGINS`; errors are JSON (`404`, `409`, `422`, `503`) without
  local paths or stack traces. Matching/tender browsing work without AI;
  questions return `503` when the local model is unavailable.
- `database.connection` gained an explicit `check_same_thread` option for
  per-request API connections while keeping CLI defaults unchanged, and closes
  connections if schema setup fails.
- `api/static/` contains a dependency-free browser workspace served at `/ui`:
  notice search/detail, cited questions over supported non-PDF documents,
  editable profile matching and optional API-key entry. No build step or
  external assets; UI assets are public while data routes stay protected.
  `GET /` returns metadata and links.
- CLI: `src/tender.py serve [--host HOST] [--port PORT]`.

## 5. Runtime data snapshot

Local data is gitignored and lives under `data/`.

| Item | Value |
| --- | ---: |
| Tenders in SQLite | 132 |
| Tenders from 2026 | 132 (stale 2016 rows removed) |
| Tenders with CPV metadata | 132 |
| Tenders with place-of-performance metadata | 132 |
| Tenders with local document paths | 35 |
| Document folders | 39 |
| Saved files | 538 |
| Tenders with extracted pages | 35 |
| Extracted pages | 4,134 |
| Tenders with chunk index rows | 30 |
| Tenders with current chunk index (matching pages/model/fingerprint) | 13 |
| Stored chunks | 18,566 |
| Extraction JSON reports | 30 |
| Batch reports | 9 |

All 35 tenders with saved paths now have extracted pages. The 7 QA benchmark
tenders are current (5 were rebuilt during the audit benchmark). Of the
remaining 28 extracted tenders, 6 have current chunk indexes, 17 have stale
page fingerprints and 5 have no chunk index; `index` or the next `ask` rebuilds
them when needed.

Download status counts (`tenders.download_status`): 117 `review_required`,
14 `buyer_docs_only`, 1 `needs_verification`.
Regenerated coverage report (`data/document_coverage.csv`, 132 notices):
97 no buyer files confirmed, 29 gaps to check, 4 needing review, 2 with common
types found.

Known data issues:

- Only 35 of 132 notices have saved buyer documents with extracted pages; most
  still lack usable buyer documents, and 22 of the 35 do not have a current
  chunk index yet.
- Buyer portals can require authorization or human verification, so a saved
  file set is never proof of completeness.
- Subject/object QA answers can pick a generic "oggetto dell'appalto" clause;
  strong anchors cover the current benchmark examples but unseen phrasing
  should be validated.

## 6. How to run

### Setup

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# optional local AI (required for ask and benchmark-rag)
.venv/bin/python -m pip install -r requirements-ai.txt
.venv/bin/python src/tender.py setup-ai
```

System tools for PDF/OCR/Office:

```bash
sudo apt install poppler-utils tesseract-ocr tesseract-ocr-ita \
  tesseract-ocr-eng tesseract-ocr-osd libreoffice openssl
```

### Offline sample

```bash
.venv/bin/python src/tender.py extract examples/ai_demo.txt --no-ai \
  --output data/extractions/first-run.json
```

### Real flow

```bash
.venv/bin/python src/tender.py ingest
.venv/bin/python src/tender.py enrich
.venv/bin/python src/tender.py download --tender-id 857524-2026
.venv/bin/python src/tender.py extract --tender-id 857524-2026
.venv/bin/python src/tender.py match --profile profiles/example-staffing.json --today 2026-12-17
.venv/bin/python src/tender.py ask 857524-2026 "What is the bid submission deadline?"
```

### Checks

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python src/tender.py benchmark
.venv/bin/python src/tender.py benchmark --no-ai
.venv/bin/python src/tender.py benchmark-matching --output-dir /tmp/opencode/matching
.venv/bin/python src/tender.py benchmark-rag --output-dir /tmp/opencode/qa
.venv/bin/ruff check src tests test_ted.py
.venv/bin/ruff format --check src tests test_ted.py
```

## 7. What is not built yet

1. **Broader extraction validation** — the extraction benchmark is small and
   uses development examples; eligibility and penalties still have no supported
   cases in the field audit.
2. **Document coverage** — 35 of 132 notices have extracted pages, 17 chunk
   indexes are stale and 5 are missing, and most buyer portals resist automated
   collection.
3. **Matching depth** — only the supported "best three of five years" turnover
   clause is decided automatically; certifications and other eligibility
   requirements remain advisory, and there is no past-performance database.
4. **RAG depth** — answers are extractive by default; optional LLM synthesis
   depends on external configuration and citation validation. Retrieval is
   heuristic/benchmark-tuned and needs validation on new tenders and languages
   beyond the current QA set.
5. **Deployment** — a local FastAPI service with a dependency-free browser
   workspace at `/ui` exists; there is still no multi-user auth/authorization,
   worker queue/scheduler process, PostgreSQL/pgvector migration, hosted object
   storage or container deployment.
6. **Release process** — `develop`, `master` and `production` exist locally but
   still need to be published and protected on the remote.

## 8. Design principles

- **Evidence first.** Every extracted value and matching decision should point
  to a file, page and passage (or a named notice field). Unsupported values
  stay blank or unknown.
- **Human in the loop.** OCR, AI suggestions, eligibility and penalties are
  always flagged for review.
- **Conservative by default.** Conflicting sources go to review; weak RAG
  evidence produces an explicit refusal; the tool does not choose a "likely"
  answer silently.
- **Local and private.** Documents and the AI model run locally; reports and API
  responses can contain document excerpts, so `data/` must stay out of Git and
  the API binds to localhost by default.
- **No legal claims.** The output is a drafting aid, not a determination of
  eligibility or the legally binding deadline.

## 9. Repository state

As of 24 December 2026:

- Current branch: `feature/matching-rag-evals`, stacked on
  `feature/project-restructure` at `f07ec28`. Matching, RAG and evaluation work
  is at `9ee575e`; the HTTP API, batch indexing, workspace, audit fixes and docs
  updates are uncommitted for review. Do not commit or push on the user's behalf.
- Remote: `origin` → `https://github.com/umairahmed30/tender-ai.git`.
- Long-lived branches `develop`, `master`, `production` and `main` share the
  baseline commit `86434dc`; only `main` currently tracks `origin/main`.
- Workflow: `feature/*` → `develop` → `master` → `production`
  (see `CONTRIBUTING.md`).
- `feature/step-1-ingestion` and `backup/*` retain the old pre-restructure
  history locally; do not publish or merge them into the new history.
  `feature/project-workflow` is an ancestor of the restructure branch and can be
  deleted after the work is merged.
- Gitignored: `.venv/`, `data/`, `*.db`, `__pycache__/`, `.env`, `sample.json`.

## 10. Where to start

| If you need to... | Start here |
| --- | --- |
| Understand the architecture | `docs/architecture.md` |
| Change ingestion/enrichment | `src/tender_ai/ingestion/ingest_ted.py` |
| Change document collection | `src/tender_ai/downloader/collect_batch.py` |
| Change PDF/OCR reading | `src/tender_ai/document_processing/document_text.py` |
| Change extraction | `src/tender_ai/extraction/extract.py` |
| Change verification | `src/tender_ai/extraction/verification.py` |
| Change matching | `src/tender_ai/matching/engine.py`, `matching/cli.py` |
| Change matching rules | `src/tender_ai/matching/services.py`, `turnover.py`, `eligibility.py` |
| Change retrieval/RAG | `src/tender_ai/rag/query.py`, `semantic_search.py`, `answer.py` |
| Batch-index saved PDFs | `src/tender_ai/rag/index_tenders.py` |
| Change the HTTP API | `src/tender_ai/api/app.py`, `api/models.py`, `api/server.py` |
| Change QA/retrieval benchmark | `src/tender_ai/evaluation/retrieval.py`, `benchmarks/qa.json` |
| Change matching benchmark | `src/tender_ai/evaluation/matching.py`, `benchmarks/matching.json` |
| Change extraction benchmark | `src/tender_ai/evaluation/benchmark.py` |
| Add a command | `src/tender_ai/cli/__init__.py` |
| Change paths/config | `src/tender_ai/core/config.py` |

## 11. Glossary

| Term | Meaning |
| --- | --- |
| **TED** | Tenders Electronic Daily, the EU procurement journal |
| **Notice / bando** | The announcement that a tender exists |
| **Buyer / stazione appaltante** | The public body running the tender |
| **CPV** | Common Procurement Vocabulary code describing the contract |
| **CIG** | Italian tender identification code |
| **NUTS** | EU regional classification used for place of performance |
| **Turnover** | Company revenue used in some eligibility tests |
| **RUP** | Italian tender procedure manager |
| **Extractive answer** | Quoted evidence from the cited page, not generated prose |

## 12. Notes for AI tools working on this repo

- Read `README.md` and `docs/architecture.md` before changing code.
- Keep the evidence/citation contract intact: do not return a value or answer
  without a source file, page and passage; weak evidence should refuse or ask
  for review.
- Treat `data/` as private runtime state, not source.
- Run the offline test suite and Ruff checks before proposing changes; some
  scan/model tests skip when local files or weights are absent.
- Do not add network calls to tests; collection tests use simulated responses
  and benchmark tests use local/fake encoders.
- Keep changes consistent with the package boundaries above.
- Do not commit, push or merge on the user's behalf unless explicitly asked.
