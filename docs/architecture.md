# Tender AI architecture

Run commands from the repository root. The command dispatcher in
[cli](../src/tender_ai/cli/) loads the selected command on demand. The older
scripts call the same dispatcher and accept the same command options.

1. [Ingestion](ingestion.md) saves TED responses, records notices in SQLite and
   follows buyer links. The refresh service coordinates retries and coverage.
2. [Document processing](../src/tender_ai/document_processing/) reads each file
   into numbered pages. [Extraction](extraction.md) applies rules, optionally
   adds candidates from the local AI model and checks citations.
3. [Reports](../src/tender_ai/reports/) produces checklists, audits and HTML.
   [Matching](../src/tender_ai/matching/) compares service aliases against titles
   and selects the best three turnover years for a supported clause.
4. [Retrieval](../src/tender_ai/rag/) rebuilds the SQLite page index per notice
   and uses phrase and topic rules. Generated answers remain future work.
5. [Evaluation](../src/tender_ai/evaluation/) scores labelled examples
   independently of the live collection process.

The [database package](../src/tender_ai/database/) owns SQLite connections,
table creation and page replacement. Existing notice and document paths stay
valid when run from the project root. No migration is needed for the restructure.

## Configuration

The defaults use data/ and log progress to stderr. For optional overrides, copy
.env.example to .env, edit it and run `source .env` in Bash before launching a
command. The application reads exported variables at startup. Choose an absolute
TENDER_DATA_DIR outside the checkout for a separate dataset. This also selects
its model directory. Benchmark answer keys still refer to their explicit files.

## Validation

Run `.venv/bin/python -m unittest discover -s tests -v`. Unit tests exercise
rules, integration tests exercise command and database boundaries, and end-to-end
tests use local buyer documents. CI skips unavailable private samples and model
weights. Run the full suite locally before release.
