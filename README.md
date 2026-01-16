# Tender AI

Tender AI helps a bidder find Italian public tenders and prepare a draft bidding checklist. It runs from the terminal and can serve an optional local browser workspace over HTTP.

A **notice** announces a tender. The buyer often publishes the actual instructions, specifications and forms on a separate website. Tender AI stores the notice, looks for relevant public files, extracts information with references to the source pages, ranks notices against a company profile and answers questions about the saved documents with page citations. A person still needs to check the results before bidding.

## Command line

After setup, run `.venv/bin/python src/tender.py --help` to list commands.
Try `.venv/bin/python src/tender.py extract examples/ai_demo.txt --no-ai` for
an offline example. Existing scripts such as `src/extract.py` still work.

See the [architecture and configuration](docs/architecture.md),
[collection guide](docs/ingestion.md) and [branch workflow](CONTRIBUTING.md).

## Try a sample without contacting TED

Run commands from the project root, the folder containing this README. Use Python 3.11 or newer. If your virtual environment is already set up, skip the first two commands.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python src/extract.py examples/ai_demo.txt --no-ai --output data/extractions/first-run.json
```

Open `data/extractions/first-run.json` and search for `79620000-6`. This is the procurement category code (CPV). Look at the evidence next to it and compare it with [the sample text](examples/ai_demo.txt). Open `data/extractions/first-run.checklist.md` to see the draft checklist.

The sample has two dates. March 4 is for questions and March 19 is for bids. The basic rules can miss the bid deadline. This makes the sample useful for testing the optional AI reader.

### Optional local AI

The setup command downloads the model once. After setup, extraction runs locally. AI suggestions need review.

```bash
.venv/bin/python -m pip install -r requirements-ai.txt
.venv/bin/python src/setup_ai.py
.venv/bin/python src/extract.py examples/ai_demo.txt --output data/extractions/with-ai.json
```

For PDFs, scans and Office files, see the [system tools and meeting examples](docs/extraction.md). OCR means reading text from a picture. Even a good scan can produce an incorrect digit. Check deadlines and prices against the cited page.

## Follow one tender

The first two commands contact external sites and update local data. The first asks TED for one recent Italian notice. Use a tender ID saved in your database in place of the example ID below. The downloader needs an existing notice. Extraction needs saved files.

```bash
.venv/bin/python src/ingest_ted.py
.venv/bin/python src/download_docs.py --tender-id 857524-2026
.venv/bin/python src/extract.py --tender-id 857524-2026 --output data/extractions/review-857524.json
```

If you already have a PDF, pass its path directly to `src/extract.py`. This skips TED and the database. Keep files from different tenders in separate runs and choose a new output name to preserve earlier reports.

| Where to look | What you will find |
| --- | --- |
| `data/raw/ted/` | Original TED responses |
| `data/tenders.db` | SQLite records linking notice IDs to saved files and collection attempts |
| `data/docs/<tender-id>/` | Buyer files, any saved notice PDF and attachment lists where available |
| `data/extractions/` | JSON reports with page text and Markdown checklists |
| `data/batches/` | Results of batch collection attempts |

Keep the data folder private. The reports can contain complete document text. A new checkout needs its own data or the sample above.

## Match notices to a company profile

`match` scores every saved notice against a JSON profile and prints a ranked shortlist with the evidence behind each decision. A profile lists service names with search phrases, optional CPV prefixes, regions and certifications, and five years of annual turnover. See [profiles/example-staffing.json](profiles/example-staffing.json).

```bash
.venv/bin/python src/tender.py enrich
.venv/bin/python src/tender.py match --profile profiles/example-staffing.json --today 2026-12-17
```

Run `enrich` once after upgrading an existing database so saved notices get CPV codes and place-of-performance data from TED. `match` reports a 0–100 score, a decision (`shortlist`, `review`, `reject`, `outside_region`, `ineligible` or `expired`) and separate signals for services, CPV, turnover, region, deadline and eligibility. Evidence names the notice field or the cited document page. Only one exact wording of the "best three of five years" turnover clause can mark a tender `ineligible`. Other wordings, minimums per lot, similar contracts, registers and required certificates are found by [extraction/requirements.py](src/tender_ai/extraction/requirements.py). They can lead to a warning such as "May not qualify alone", never to a rejection. Use `--format json`, `--include-all`, `--tender-id`, `--limit` or `--index` (extract document pages first to enable document-based turnover checks).

## Ask questions about saved documents

`ask` retrieves passages from a tender's saved documents and answers with page citations. On first use it reads supported tender files locally, splits the pages into chunks and stores embeddings in SQLite; later questions reuse the index. It needs the optional local AI model.

```bash
.venv/bin/python -m pip install -r requirements-ai.txt
.venv/bin/python src/tender.py setup-ai
.venv/bin/python src/tender.py ask 857524-2026 "What is the bid submission deadline?"
```

Retrieval combines multilingual MiniLM embeddings with transparent Italian phrase expansion, weighted topic words and expected-value hints (for example a date for deadlines). Answers are extractive quotations with `[file, p. N]` citations by default. When evidence is weak or the question is off-topic, `ask` refuses instead of guessing. `--llm` optionally uses an OpenAI-compatible chat endpoint configured with `TENDER_LLM_API_KEY`, `TENDER_LLM_MODEL` and `TENDER_LLM_BASE_URL`; answers without a valid page citation fall back to extracts. Use `--json`, `--top`, `--min-score` or `--refresh` to adjust output. Always open the cited page; answers are evidence excerpts, not legal advice.

To prepare several saved tenders ahead of time, run `index`:

```bash
.venv/bin/python src/tender.py index --limit 5
.venv/bin/python src/tender.py index --tender-id 857524-2026
```

It extracts supported saved document pages and builds chunk embeddings, reusing unchanged tenders. Add `--refresh` to re-read pages/rebuild embeddings, or `--extract-only` to skip the AI model. Failures for one tender are reported without stopping the batch.

## Serve the results over HTTP

The optional HTTP layer exposes the same SQLite data, matching engine and cited
QA through FastAPI, along with a local browser workspace. Start it locally:

```bash
.venv/bin/python src/tender.py serve --host 127.0.0.1 --port 8000
# http://127.0.0.1:8000/ui      browser workspace
# http://127.0.0.1:8000/docs    interactive API documentation
```

The `/ui` workspace searches and inspects saved notices, ranks them against an
editable profile, and asks cited questions about downloaded documents. It uses
only the local API and has no build step or external assets. Endpoints cover
health, paginated tender search/detail, profile matching and cited questions
(`POST /tenders/{id}/questions`). Set `TENDER_API_KEY` to require an
`X-API-Key` header on API routes except `/health`, and `TENDER_CORS_ORIGINS` to
allow a separate browser client. See [the API guide](docs/api.md) for request
examples and error behavior. Questions need the optional local AI model;
matching, the workspace and tender browsing work with the core install.

## Find the code

The short files in `src/` start commands. The code they run lives in [src/tender_ai](src/tender_ai/). To understand extraction first, start at [extract()](src/tender_ai/extraction/extract.py) and follow its calls in order.

| Task | Start here |
| --- | --- |
| Save notices and buyer links | [ingestion/ingest_ted.py](src/tender_ai/ingestion/ingest_ted.py) |
| Follow a notice and handle missing links | [downloader/collect_batch.py](src/tender_ai/downloader/collect_batch.py) |
| Visit buyer pages and select files | [public_pdf.py](src/tender_ai/downloader/public_pdf.py), [bid_files.py](src/tender_ai/downloader/bid_files.py), [portal rules](src/tender_ai/downloader/portals/) |
| Read a PDF or improve a blurry scan | [document_processing/document_text.py](src/tender_ai/document_processing/document_text.py) |
| Check deadlines and supporting evidence | [deadlines.py](src/tender_ai/extraction/deadlines.py), [verification.py](src/tender_ai/extraction/verification.py) |
| Build the bidding checklist | [reports/checklist.py](src/tender_ai/reports/checklist.py) |
| Match notices to a profile | [matching/engine.py](src/tender_ai/matching/engine.py), [matching/cli.py](src/tender_ai/matching/cli.py) |
| Ask cited questions | [rag/semantic_search.py](src/tender_ai/rag/semantic_search.py), [rag/answer.py](src/tender_ai/rag/answer.py) |
| Serve the HTTP API | [api/app.py](src/tender_ai/api/app.py), [api/server.py](src/tender_ai/api/server.py) |
| Review coverage and generate briefings | [reports/](src/tender_ai/reports/) |
| Change benchmarks | [evaluation/matching.py](src/tender_ai/evaluation/matching.py), [evaluation/retrieval.py](src/tender_ai/evaluation/retrieval.py) |
| Refresh documents | [services/refresh_app.py](src/tender_ai/services/refresh_app.py) |
| Change shared paths or database tables | [config.py](src/tender_ai/core/config.py), [database/connection.py](src/tender_ai/database/connection.py) |

When importing from Python, put `src` on the Python path and use package names such as `from tender_ai.extraction.extract import extract`. The terminal commands already handle the import path.

## Other commands

- `src/collect_batch.py --limit 5` processes up to five notices from queued work and recent TED results.
- `src/refresh_app.py` retries unresolved notices, collects a batch, checks previous downloads and updates coverage. Adding `--daily` repeats this every 24 hours while the process stays open. Run extraction separately.
- `src/check_documents.py` writes `data/document_coverage.csv` for reviewing the files collected.

Run these with `.venv/bin/python`. The first two commands use the network. Buyer sites can require authorization or human verification. A saved file alone cannot establish that all required documents were found. For ASMECOMM, even a successful download may currently show `review_required`. Check the individual entries in `attachments-*.json` to see what was saved and skipped.

## Check a change

```bash
.venv/bin/python -m unittest discover -s tests -v
```

[Collection tests](tests/integration/test_collection.py) use simulated website responses and a temporary database. Some scan and model tests need local files. Check the test output for skipped cases. Running `test_ted.py` directly makes a live API request and writes `sample.json`.

For optional style checks, install Ruff and run the following from the project root.

```bash
.venv/bin/python -m pip install ruff
.venv/bin/ruff check src tests test_ted.py
.venv/bin/ruff format --check src tests test_ted.py
```

## Measure extraction accuracy

Run the benchmark from the project root. Both commands work offline after setup.

```bash
.venv/bin/python src/benchmark.py
.venv/bin/python src/benchmark.py --no-ai
```

Open `data/benchmarks/ai.md` and `data/benchmarks/rules.md` to compare the runs. Each command replaces its own Markdown and JSON reports. Check the number of files tested and any warnings before comparing percentages. Missing local files are listed and excluded. If the model is unavailable the AI run reports the fallback to rules.

The [answer key](benchmarks/cases.json) covers seven buyer PDFs from five tenders, two simulated scans of pages from those tenders and two fictional texts. The examples are for development. To estimate performance on new tenders, set aside fresh documents and label them before running the extractor.

- Each file is read independently, without TED dates. Two documents for the same tender can state different deadlines. The benchmark checks the date printed in each document. It cannot establish which deadline legally applies.
- Each labelled field counts once. Only the first candidate in the extraction report is scored. A missing value, a wrong value or an unreadable file counts as a miss. The report also counts how often the value and the labelled page both match.
- Amounts are compared in euros after formatting differences are removed. For example, €695.250,01 equals 695250.01. Guarantees compare the percentage only. Deadlines include the time when labelled. A review flag can accompany a correct value.
- A field marked `null` should remain blank. These checks are reported separately. Unlabelled fields and additional candidates are ignored.

### Add a new example

Copy an entry in `benchmarks/cases.json`. Enter the file path relative to the project root. Read the original document and record each expected value and its page number, counting from 1. Use page 1 for a photo. For example, a 2% guarantee printed on page 16 becomes `"guarantee": ["2%", 16]`. Use `deadline`, `contract_value`, `cpv`, `duration` or `guarantee`. Leave out any field you have not verified.

To try a separate answer key, run `.venv/bin/python src/benchmark.py --cases path/to/cases.json`. Save any reports you want to keep before rerunning.

### Test table extraction separately

The [table benchmark](benchmarks/tables.json) uses five other buyer PDFs and three compressed copies of individual pages. The PDF files must already be in the locations listed in the answer key. Run from the project root with Poppler and OCR installed.

```bash
bash benchmarks/prepare_scans.sh
.venv/bin/python src/benchmark.py --cases benchmarks/tables.json --output-dir data/benchmarks/tables
```

The first command regenerates three local JPEGs in `data/benchmarks/scans/`. The second writes [the table report](data/benchmarks/tables/ai.md) separately from the original benchmark. Check that the report includes all eight files.

[Table rules](src/tender_ai/extraction/tables.py) use the positions of headings and codes on the same PDF page. For example, a long bus description can put the CPV code several lines below the heading. The extractor also looks for an estimated total when the euro symbol appears only in the column heading. It preserves the number as printed and flags the currency for review. Check the cited page for other lots and prices. These checks cover specific fields and leave the full table in the source document.

## Measure matching and question answering

The matching and QA benchmarks run offline against the local database and extracted pages. They print a Markdown summary and write `matching.md`/`matching.json` or `rag.md`/`rag.json` under the chosen output folder.

```bash
.venv/bin/python src/tender.py benchmark-matching --output-dir data/benchmarks/matching
.venv/bin/python src/tender.py benchmark-rag --output-dir data/benchmarks/rag
```

- Matching: the [matching answer key](benchmarks/matching.json) scores labelled decisions, signal statuses and evidence for example profiles, then checks the same profiles over all saved notices. Latest run on 24 December 2026: **11/11 checks (100%)**, with 350 notices evaluated.
- Eligibility and penalties: `benchmark-requirements` compares the clauses found with the [draft labels](benchmarks/labels/README.md), which also lists the results and their limits.
- Question answering: the [QA answer key](benchmarks/qa.json) labels expected facts, acceptable file/page citations and one off-topic refusal across seven tenders with indexed pages (including fresh `867589-2026` cases). Latest local run: **39/39 correct answers (100%)**; facts 38/38, citations 38/38, refusal 1/1, extractive mode.
- Both benchmarks are small development samples over the current local dataset, not estimates of production accuracy. Add labelled cases before comparing changes, and review the generated reports for warnings or skipped notices. The QA set includes subject/object questions for some tenders; ambiguous wording and unseen layouts remain a known limitation.
