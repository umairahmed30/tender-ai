# Tender AI walkthrough

Audit date: 31 December 2026. Audited commit: `44c87e7` (`develop`). This is an evidence-based walkthrough: claims cite a file path, test name, or commit hash. Where the repository does not contain evidence, the entry says **NOT EVIDENCED**.

## What it does

- **Collects and reads Italian public tenders.** It ingests notices from TED and ANAC, visits buyer sites for documents, turns PDFs/scans/Office files into numbered pages, and extracts cited deadlines, amounts, CPV codes, eligibility rules and penalties (`backend/tender_ai/ted/`, `backend/tender_ai/anac/`, `backend/tender_ai/collector/`, `backend/tender_ai/documents/`, `backend/tender_ai/extraction/`). The local API and Next.js workspace expose the data (`backend/tender_ai/api/`, `frontend/app/`).
- **Runs a bounded daily tender watch.** It samples recent Italian contract notices, lets a scout inspect/dismiss/hand off one notice, then has a reviewer read raw lot dates and either verify the submission time or flag human review (`backend/tender_ai/watch/daily.py`: `QUERY`, `run`, `consistent_date`; `backend/tender_ai/watch/models.py`: `choose_action`).
- **Remembers decisions in a SQLite ledger.** The ledger stores evidence snapshots, outcomes and reasons, reopens a notice when title/buyer/raw lot dates change, and exposes the unresolved human-review queue (`backend/tender_ai/watch/ledger.py`: `SCHEMA`, `changed`, `save`, `review_queue`, `resolve`).
- **Exposes two local MCP tools over stdio.** `check_bid_deadline` checks up to eight caller-supplied plain-text pages using local extraction rules; `list_open_reviews` reads the watch review queue (`backend/tender_mcp.py`; server config in `.mcp.json`).
- **Supports an agent-assisted change workflow.** A Claude Code skill, a read-only evidence reviewer, a post-edit hook, GitHub Actions checks, offline recorded-trace replays and a three-case model-eval scorecard live in `.claude/`, `.github/workflows/` and `evals/` (`README.md`; `evals/watch_cases.json`; `examples/daily-watch/model-scorecard.json`; `examples/daily-watch/ollama-scorecard.json`).

## How it was built

### Repository layout and architecture

| Piece | Files | Role / evidence |
| --- | --- | --- |
| Scout agent | `backend/tender_ai/watch/daily.py` (`run`, scout prompt and loop) | Chooses `search_ted`, then `inspect_notice` / `handoff` / `dismiss` from at most three fetched notices; records each decision and observation in `trace.jsonl`. |
| Reviewer agent | `backend/tender_ai/watch/daily.py` (`run`, reviewer prompt and loop) | Receives the handed-off notice, must request `read_lot_dates`, then chooses `verify_submission_time` or `flag_for_review`; conflicting/malformed dates trigger one correction attempt and then a manual-review guard. |
| Model adapters | `backend/tender_ai/watch/models.py` (`BACKENDS`, `ollama_action`, `claude_action`, `choose_action`) | Supports `claude`, `codex` and `ollama`; each call supplies an action schema with allowed actions and notice/reason fields. |
| SQLite ledger | `backend/tender_ai/watch/ledger.py` (`transaction`, `changed`, `save`, `review_queue`, `resolve`) | Uses `watch.sqlite3` with a `reviews` table keyed by `(notice, run_id)`; `BEGIN IMMEDIATE` serializes writers; `review_queue` opens the DB read-only. |
| Run state / activity | `backend/tender_ai/watch/daily.py` (`execute`), `backend/tender_ai/watch/activity.py` (`summarize`) | Writes isolated timestamped run folders with `trace.jsonl` and `result.json`; `status` groups completed, failed and interrupted attempts by UTC day. |
| MCP server | `backend/tender_mcp.py` | `FastMCP("Tender AI")` declares typed Pydantic outputs `DeadlineResult` and `OpenReviews`. `check_bid_deadline(pages)` delegates to `tender_ai.extraction.extract.extract`; `list_open_reviews(limit)` delegates to `ledger.review_queue`. |
| MCP config | `.mcp.json` | Starts `./.venv/bin/python backend/tender_mcp.py` over stdio as server `tender-ai`. |
| Stdio eval | `evals/test_deadline_mcp.py` (`DeadlineContract.test_stdio_contract`, `test_queue_tracks_human_resolution`) | Starts the same stdio server configured in `.mcp.json`, calls tools through the MCP client, and asserts `result.structuredContent`, evidence text, page numbers, citation checks, validation errors and queue resolution. |
| Watch regression tests | `backend/tests/test_daily_watch.py`, `backend/tests/test_watch_memory.py`, `backend/tests/test_watch_activity.py`, `backend/tests/test_watch_claude.py`, `backend/tests/test_watch_ollama.py`, `backend/tests/test_watch_scorecard.py` | Cover harness rules, ledger behavior, activity summary, mocked provider adapters and scorecard checks. |
| Claude Code skill | `.claude/skills/tender-change/SKILL.md` | Defines the ticket -> reproduce -> implement via existing extractor -> evidence-review -> run base suite and stdio eval workflow; also says to replay watch traces for watch changes. |
| Review agent definition | `.claude/agents/evidence-reviewer.md` | Read-only tools (`Read, Grep, Glob`); traces a value from input page through extraction/verification to client-visible response and checks watch ledger failure modes. |
| Post-edit hook | `.claude/settings.json`, `.claude/hooks/check_agent_change.py` | `PostToolUse` on `Edit|Write|MultiEdit` runs the hook. It chooses watch tests/replays for watch-path edits and the stdio MCP eval for `.mcp.json`, `backend/tender_mcp.py`, `ledger.py`, `requirements-agent.txt` or the eval file. |
| CI checks | `.github/workflows/checks.yml` | Pushes/PRs: installs `requirements-agent.txt`, runs watch tests, `evals/test_deadline_mcp.py -v`, and four `evals/replay_watch.py` invocations. |
| Main CI | `.github/workflows/ci.yml` | Backend: ruff check/format, `python -m unittest discover -s tests`. Frontend: Node 22, `npm ci`, lint, typecheck, test, build. |
| Hosted watch | `.github/workflows/daily-watch.yml` | Scheduled at `17 6 * * *`, gated by `vars.TENDER_HOSTED_WATCH == 'true'`; uses `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` and Actions cache for `data/watch/watch.sqlite3`. |
| Model-eval cases | `evals/watch_cases.json`, `evals/model_watch.py`, `examples/daily-watch/model-scorecard.json`, `examples/daily-watch/ollama-scorecard.json` | Three synthetic cases: choose reception over supplies, escalate conflicting lots, reject irrelevant feed. `score` checks disposition, selected notice, raw dates, queue and first reviewer decision. Recorded scorecards say Codex 3/3 (13 model decisions) and Ollama 3/3 (12 decisions). |
| Recorded traces | `examples/daily-watch/*.jsonl` | Five trace files: `live-run.jsonl`, `stateful-run.jsonl`, `next-run.jsonl`, `scheduled-run.jsonl`, `ollama-scheduled-run.jsonl`; four are replayed by CI. |

### Git history

- Agent/watch tooling, MCP server, stdio eval, Claude Code files and CI check workflow were introduced together in commit `2a42419` (“Add autonomous tender watch and agent tooling”, 33 files, 1553 insertions).
- The reflog also contains unreachable commit `5900ba6` with the same message; `git diff 5900ba6 2a42419 -- backend/tender_mcp.py evals/test_deadline_mcp.py` is empty. `44c87e7` is the current `develop` HEAD.
- The broader app history includes the backend/frontend split in `8f71b7e`, CI addition in `f07ec28`, and branch/release documentation in `adc926d`.
- Commit messages in the audited history are feature/docs/ci/refactor/merge commits; there is no commit message explicitly labeled as a bug fix and no commit containing a pre-fix watch/MCP implementation.

## What broke and how I fixed it

**Evidence note.** Git history does not contain a commit that shows the buggy version before a separate fix for the agent/watch code. `backend/tender_mcp.py`, `evals/test_deadline_mcp.py` and the watch tests were all added in `2a42419` (mirrored by unreachable `5900ba6`). The entries below therefore separate the behavior guarded by tests from historical claims that are not in git. Only real, repository-evidenced items are listed.

### 1. Missing typed MCP output schema (reported in README; historical breakage NOT EVIDENCED in git)

- **What was reported to break:** `README.md` says the first implementation returned a plain Python dictionary; direct calls produced dates, but over stdio the SDK client received no structured result. **The pre-fix plain-dictionary implementation is NOT EVIDENCED in git history:** every commit containing `backend/tender_mcp.py` (`2a42419` and unreachable `5900ba6`, identical for this file) already declares Pydantic output models.
- **How it shows up in the current contract:** `evals/test_deadline_mcp.py::DeadlineContract::test_stdio_contract` calls `check_bid_deadline` through `stdio_client`/`ClientSession` and reads `result.structuredContent["verification"]["status"]` and `result.structuredContent["matches"]`; it also checks `evidence`, `page`, `citation_checked` and invalid-input `isError`. `test_queue_tracks_human_resolution` reads `result.structuredContent["items"]` from `list_open_reviews`.
- **Current fix / introducing commit:** `2a42419` adds `Verification`, `DeadlineMatch`, `DeadlineResult`, `ReviewItem` and `OpenReviews` Pydantic models in `backend/tender_mcp.py` and annotates `check_bid_deadline(...) -> DeadlineResult` and `list_open_reviews(...) -> OpenReviews`. Diff summary: both `backend/tender_mcp.py` (76 new lines) and `evals/test_deadline_mcp.py` (79 new lines) are added in that commit; no separate fix diff exists.
- **What guards it now:** `evals/test_deadline_mcp.py::DeadlineContract::test_stdio_contract` and `test_queue_tracks_human_resolution`; both run in `.github/workflows/checks.yml` and in `.claude/hooks/check_agent_change.py` when MCP/ledger/requirements paths change.

### 2. Stale human resolution and duplicate reviews after an amendment (guarded failure mode; pre-fix commit NOT EVIDENCED)

- **Failure mode:** an unchanged rerun must not duplicate a review; if title/buyer/raw lot dates change, a notice must reopen with a new `run_id`; resolving the old revision must be rejected; after resolution the queue must be empty.
- **How it is exercised:** `backend/tests/test_watch_memory.py::MemoryTests::test_duplicates_amendments_and_stale_human_decisions` runs a watch to `verify_submission_time`, checks an unchanged rerun returns `unchanged`, resolves the item and checks the queue is empty, changes `lot_dates` to `[]`, runs a new review, asserts the queue holds the new `run_id`, asserts `ledger.resolve` raises `ValueError` for the stale first `run_id`, and asserts the next rerun is `unchanged`. Related guards: `test_failed_attempt_is_retryable`, `test_retry_after_busy_writer`, `test_unselected_candidate_remains_eligible` in the same file.
- **Implementation / introducing commit:** `backend/tender_ai/watch/ledger.py` (`changed` compares the JSON evidence snapshot; `resolve` updates only `rowid IN (LATEST)` unresolved non-dismissed rows) and `backend/tender_ai/watch/daily.py` (`execute` wraps fetch/run/save in one transaction). Commit `2a42419` added `ledger.py`, `daily.py` and `test_watch_memory.py` together (97/242/73 new lines); no earlier buggy commit exists in the repo.
- **What guards it now:** `backend/tests/test_watch_memory.py`, run by `.github/workflows/checks.yml` (`test_*watch*.py`) and by the post-edit hook.

### 3. Scout duplicate inspection and invalid decisions (guarded failure mode; pre-fix commit NOT EVIDENCED)

- **Failure mode:** the model can repeat an already-inspected notice, choose an action outside the allowed set, or claim a consistent date when raw dates are missing/conflicting/malformed. The harness bounds actions and repairs once where allowed; the scorecard also refuses to hide a wrong first reviewer decision behind a later guard correction.
- **How it is exercised:** `backend/tests/test_daily_watch.py::WatchTests::test_duplicate_inspection_gets_one_correction` feeds a repeated `inspect_notice`, expects an `inspection_check` observation listing the remaining inspectable ID, and still reaches the correct notice. `test_bad_action_stops_before_fetch` asserts an invalid action raises `ValueError` before fetch. `test_consistent_dates_and_missing_dates` asserts conflicting/invalid dates end as `flag_for_review`. `backend/tests/test_watch_scorecard.py::ScorecardTests::test_guard_does_not_hide_wrong_first_decision` asserts `first_review_decision` is false when the reviewer first chose `verify_submission_time` on missing dates even though the final disposition was corrected.
- **Implementation / introducing commit:** `backend/tender_ai/watch/daily.py` (`step` validates actions/notice/reason; `inspection_check` correction at most once; reviewer loop of two attempts; `manual_review` guard) and `evals/model_watch.py` (`score`). Commit `2a42419` added `daily.py`, `model_watch.py` and both test files together; no separate fix commit exists.
- **What guards it now:** `backend/tests/test_daily_watch.py`, `backend/tests/test_watch_scorecard.py`, the four committed trace replays in `evals/replay_watch.py`, `.github/workflows/checks.yml`, and the post-edit hook.

## How it is tested

### Test/check inventory

| Area | Evidence | Runs in CI |
| --- | --- | --- |
| MCP stdio contract | `evals/test_deadline_mcp.py` (2 async tests; 4 valid + 4 invalid `check_bid_deadline` inputs; seeded/resolved `list_open_reviews` queue) | `.github/workflows/checks.yml` |
| Watch harness, ledger, activity, adapters, scorecard | `backend/tests/test_*watch*.py` (15 tests) | `.github/workflows/checks.yml` |
| Recorded watch replays | `evals/replay_watch.py` against `examples/daily-watch/stateful-run.jsonl`, `next-run.jsonl`, `scheduled-run.jsonl`, `ollama-scheduled-run.jsonl`; checks tool sequence, final result, trace and persisted queue | `.github/workflows/checks.yml` |
| Backend suite | `backend/tests/` unit/integration/end-to-end tests | `.github/workflows/ci.yml`: ruff, format, `unittest discover -s tests` |
| Frontend suite | `frontend/tests/` plus lint/typecheck/build scripts | `.github/workflows/ci.yml`: Node 22, `npm ci`, lint, typecheck, test, build |
| Model evaluation cases | `evals/watch_cases.json` (3 synthetic cases) and `evals/model_watch.py` | Not run in offline CI; recorded scorecards are committed in `examples/daily-watch/model-scorecard.json` and `ollama-scorecard.json` |

### Observed in this audit (31 December 2026, repo root `.venv`, Python 3.12.16)

- `.venv/bin/python evals/test_deadline_mcp.py -v` -> 2 tests, OK.
- `.venv/bin/python -m unittest discover -s backend/tests -p 'test_*watch*.py' -v` -> 15 tests, OK.
- Four `evals/replay_watch.py` invocations above -> completed and printed the recorded outcomes (`verify_submission_time` for `903543-2026` and `903890-2026`; `no_relevant_notice` for the two scheduled/Ollama traces).
- `../.venv/bin/python -m unittest discover -s tests` from `backend/` -> 390 tests, OK (6 skipped).

### Untested / not evidenced

- **Post-edit hook behavior:** `.claude/hooks/check_agent_change.py` is referenced by `.claude/settings.json`, but no test file exercises it; grep across `backend/tests`, `tests`, `evals` and `.github` finds no hook test. It also returns exit code 2 if `.venv/bin/python` is missing.
- **Live provider runs in CI:** offline CI uses recorded traces and mocked adapter tests (`backend/tests/test_watch_claude.py`, `test_watch_ollama.py`); fresh Codex/Claude/Ollama evaluations require external accounts/Ollama and are not run in `.github/workflows/checks.yml` or `ci.yml`.
- **Hosted watch workflow:** `.github/workflows/daily-watch.yml` is gated off unless `vars.TENDER_HOSTED_WATCH == 'true'` and requires `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`; no run artifact from that workflow is tested in the repo.
- **Frontend checks in this audit:** the commands are defined in `.github/workflows/ci.yml` and `frontend/package.json`, but this audit did not run them.
- **MCP coverage scope:** `evals/test_deadline_mcp.py` exercises the stdio contract and eight inputs; it does not exhaustively test extraction rules (separate backend unit tests exist, e.g. `backend/tests/unit/test_deadlines.py`, `test_verification.py`).
- **Historical pre-fix state for the typed-schema bug:** NOT EVIDENCED in git history.

## Limitations and next steps

- **MCP deadline tool is narrow by design.** `check_bid_deadline` accepts 1-8 caller-supplied plain-text pages of 1-8000 characters each, runs local extraction rules, and returns citations relative to those supplied pages; it does not fetch documents or call a model (`backend/tender_mcp.py`). `list_open_reviews` is read-only; closing a review is done through the CLI `resolve` path (`backend/tender_ai/watch/daily.py`, `backend/tender_ai/watch/ledger.py`).
- **Watch scope is fixed.** `backend/tender_ai/watch/daily.py` queries TED for Italian `cn-standard` notices, limits to 3 notices, and prompts for a staffing/reception/on-site services bidder; it depends on network access to TED. Model backends require Codex CLI login, Anthropic API credentials, or local Ollama (`backend/tender_ai/watch/models.py`; `README.md`).
- **Hosted watch state is not durable beyond cache.** `.github/workflows/daily-watch.yml` restores/saves `data/watch/watch.sqlite3` through Actions cache; `README.md` documents that cache eviction starts a fresh ledger and hosted/local ledgers are independent.
- **Application-wide limitations from `backend/docs/project-status.md`:** no login and one local user; hosting not started; answer key was written by an AI and not human-checked, so reported benchmark percentages are estimates; the LLM reading is built/tested without a real model and is not measured; reminders show only inside the app; no email messages; many buyer sites refuse tools or answer only in Italy and about 1,000 open tenders still awaited a first visit as of 29 December 2026.
- **Next steps named in `backend/docs/project-status.md`:** run the first complete update, get a human-checked answer key, run the LLM comparison with a key, fill company records, add messages/email, and add logins/hosting/shared database for other people.
- **Agent-workflow next steps supported by repo gaps:** add a test for `.claude/hooks/check_agent_change.py` (currently NOT EVIDENCED) and decide whether to keep or clarify the typed-schema historical claim in `README.md` (pre-fix commit NOT EVIDENCED).
