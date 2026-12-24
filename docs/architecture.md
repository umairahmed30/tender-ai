# Tender AI architecture

Run commands from the repository root. The command dispatcher in
[cli](../src/tender_ai/cli/) loads the selected command on demand. The older
scripts call the same dispatcher and accept the same command options.

1. [Ingestion](ingestion.md) saves TED responses, records notices in SQLite and
   follows buyer links. The refresh service coordinates retries and coverage.
   Notices also store CPV codes and place of performance (`cpv_codes`,
   `place_of_performance`); `enrich` backfills these fields from saved TED
   responses for existing databases.
2. [Document processing](../src/tender_ai/document_processing/) reads each file
   into numbered pages. [Extraction](extraction.md) applies rules, optionally
   adds candidates from the local AI model and checks citations.
3. [Reports](../src/tender_ai/reports/) produces checklists, audits and HTML.
   [Matching](../src/tender_ai/matching/) evaluates a company profile against
   saved notices with explainable signals for services, CPV prefixes, place of
   performance (NUTS → Italian region), deadlines, turnover and eligibility.
   Each notice receives a score, a decision (`shortlist`, `review`, `reject`,
   `outside_region`, `ineligible`, `expired`) and evidence citations. Turnover
   is only decided for the supported "best three of five years" clause; other
   eligibility clauses are advisory and require review.
4. [Retrieval](../src/tender_ai/rag/) splits extracted pages into overlapping
   word chunks stored in `page_chunks` with model and page fingerprints in
   `chunk_index`, so unchanged tenders are not re-embedded. Search combines
   multilingual MiniLM cosine similarity, weighted lexical query expansion
   (English questions → Italian tender phrases and topic hints) and strong
   phrase anchors (subject/object clauses, overall value, bid vs performance
   guarantee). Answers are extractive quotations with validated page citations;
   optional OpenAI-compatible generation is accepted only when it cites a
   retrieved file and page. Weak or off-topic questions return an explicit
   refusal with no citations.
5. [Evaluation](../src/tender_ai/evaluation/) scores labelled examples
   independently of the live collection process: extraction (`benchmark.py`),
   matching (`matching.py` + `benchmarks/matching.json`) and cited QA
   (`retrieval.py` + `benchmarks/qa.json`). Reports separate fact, citation and
   refusal accuracy and skip notices whose local pages are missing.
6. The unified CLI exposes `ingest`, `enrich`, `download`, `collect`, `refresh`,
   `setup-ai`, `extract`, `check-documents`, `check-extraction`, `check-fields`,
   `brief`, `search`, `ask`, `index`, `match`, `serve`, `benchmark`,
   `benchmark-matching` and `benchmark-rag`. The older `src/*.py` launchers
   delegate to the same dispatcher.
7. [The API](../src/tender_ai/api/) wraps the same services in FastAPI:
   notice search/detail, profile matching and cited questions. It keeps the
   engine's evidence contract and adds optional API-key and CORS settings. The
   dependency-free `/ui` workspace in `api/static/` consumes those endpoints
   for tender browsing, profile screening and cited questions. See
   [the API guide](api.md).

The [database package](../src/tender_ai/database/) owns SQLite connections,
table creation, page replacement and chunk-index storage. Existing notice and
document paths stay valid when run from the project root. Schema additions are
created automatically by `database()`.

## Matching pipeline

`matching/engine.py` loads saved notices and their extracted pages, then emits
six signals per notice: services (weight 35), CPV prefix (30), turnover (15),
region (10), deadline (5) and eligibility (5). `matching/services.py` validates
profiles, matches service aliases across notice titles and returns notice
deadlines. `matching/turnover.py` parses the narrow five-year turnover clause,
checks the best three of five years and reports conflicts or missing history.
`matching/eligibility.py` surfaces other eligibility clauses for human review.
Decision ordering puts hard exclusions (`outside_region`, `ineligible`,
`expired`) ahead of rejection, while `review` marks uncertain cases.
`reports/brief_tenders.py` reuses the engine for HTML briefings.

## Retrieval pipeline

`rag/ask.py` ensures page text exists (extracting supported saved documents on
demand), calls `semantic_search.build_index()`, then `answer.answer_question()`.
`rag/index_tenders.py` reuses the same fingerprint-aware extraction and
embedding steps to prepare saved tenders in a batch, reporting failures per
notice. Indexing skips work when the page fingerprint and model ID in
`chunk_index` are current.
`rag/query.py` detects topics (deadline, clarification deadline, CPV, turnover,
value, guarantee, penalties, duration, subject, etc.), expands English question
words into weighted Italian phrases, defines regex hints/anchors and avoid
phrases for distractors. `rag/answer.py` extracts sentence and table candidates,
ranks them with the encoder and lexical features, produces one best cited
excerpt (or a few where configured), and refuses when semantic/lexical evidence
is too weak. `--llm` calls an OpenAI-compatible chat endpoint only when
configured; invalid or missing citations fall back to the extractive path.

## Configuration

The defaults use data/ and log progress to stderr. For optional overrides, copy
.env.example to .env, edit it and run `source .env` in Bash before launching a
command. The application reads exported variables at startup. Choose an absolute
TENDER_DATA_DIR outside the checkout for a separate dataset. This also selects
its model directory. Benchmark answer keys still refer to their explicit files.
Optional LLM settings for `ask --llm` are `TENDER_LLM_API_KEY`,
`TENDER_LLM_MODEL` and `TENDER_LLM_BASE_URL` (default
`https://api.openai.com/v1`). HTTP API settings are `TENDER_API_HOST`,
`TENDER_API_PORT`, `TENDER_API_KEY` and `TENDER_CORS_ORIGINS`. The local AI extra
(`requirements-ai.txt`) is needed for embeddings and `ask`; `requirements.txt`
covers core extraction, matching, the HTTP API and the offline test suite.

## Validation

Run `.venv/bin/python -m unittest discover -s tests -v`. Unit tests exercise
rules, query expansion, chunking, retrieval/answer ranking, evaluation harnesses
and matching; integration tests exercise command dispatch, the HTTP API and
database boundaries; end-to-end tests use local buyer documents. CI skips
unavailable private samples and model weights. Run the full suite locally before
release.

The latest local development benchmarks are matching 11/11 (100%) over 132
evaluated notices and QA 39/39 (100%: 38/38 facts, 38/38 citations, 1/1
refusal) over seven indexed tenders in extractive mode. They are small labelled
samples and do not replace review of the cited pages.
