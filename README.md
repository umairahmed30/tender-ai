# Tender AI

Tender AI collects Italian public tenders (TED and ANAC), extracts cited deadlines, amounts, CPV codes, eligibility rules and penalties from buyer documents, and exposes them through a local API and Next.js workspace. A bounded daily watch uses a scout and reviewer to triage recent notices and queue uncertain deadlines for human review. Everything runs locally; hosted execution is opt-in.

## What it does

- **Collect and extract:** fetches notices, downloads buyer documents, converts PDFs/scans/Office files to numbered pages, and extracts cited fields (`backend/tender_ai/ted/`, `anac/`, `collector/`, `documents/`, `extraction/`).
- **Daily tender watch:** samples recent Italian contract notices, lets a scout inspect/dismiss/hand off one notice, and has a reviewer check raw lot dates before verifying the submission time or flagging human review (`backend/tender_ai/watch/daily.py`, `models.py`).
- **SQLite ledger:** stores evidence snapshots and outcomes, reopens changed notices, and tracks the unresolved human-review queue (`backend/tender_ai/watch/ledger.py`).
- **MCP tools over stdio:** `check_bid_deadline` checks caller-supplied plain-text pages with local rules; `list_open_reviews` reads the watch review queue (`backend/tender_mcp.py`, `.mcp.json`).
- **Agent workflow and evals:** a Claude Code skill/review agent/post-edit hook, GitHub Actions checks, offline trace replays and three synthetic model-eval cases (`evals/`, `.claude/`, `.github/workflows/`).

## Architecture sketch

```text
backend/
  tender_mcp.py            MCP stdio server: check_bid_deadline, list_open_reviews
  tender_ai/
    ted/, anac/            notice ingestion
    collector/, documents/ buyer docs -> numbered pages
    extraction/            cited fact extraction and verification
    watch/
      daily.py             scout + reviewer harness, run artifacts, status/queue/resolve CLI
      models.py            claude / codex / ollama action adapters
      ledger.py            SQLite watch.sqlite3: evidence, outcomes, review queue
      activity.py          UTC-day run summary
    api/                   local HTTP API
frontend/                  Next.js workspace
.claude/                   skill, evidence-reviewer agent, post-edit hook
.github/workflows/         checks.yml (watch + MCP eval), ci.yml (backend + frontend), daily-watch.yml
evals/
  test_deadline_mcp.py     MCP stdio contract eval
  replay_watch.py          offline replay of recorded traces
  watch_cases.json         three synthetic model-eval cases
  model_watch.py           live model scorecard runner
examples/daily-watch/      recorded traces and Codex/Ollama scorecards
```

## Local checks

Requires Python 3.12 (used by CI) and Node 22 for frontend CI.

### MCP stdio eval and watch checks

From the repo root:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-agent.txt
.venv/bin/python evals/test_deadline_mcp.py -v
.venv/bin/python -m unittest discover -s backend/tests -p 'test_*watch*.py' -v
.venv/bin/python evals/replay_watch.py
.venv/bin/python evals/replay_watch.py examples/daily-watch/next-run.jsonl
.venv/bin/python evals/replay_watch.py examples/daily-watch/scheduled-run.jsonl
.venv/bin/python evals/replay_watch.py examples/daily-watch/ollama-scheduled-run.jsonl
```

### CI checks locally

Backend (matches `.github/workflows/ci.yml`):

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt ruff==0.14.10
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/python -m unittest discover -s tests
```

Frontend:

```bash
cd frontend
npm ci
npm run lint && npm run typecheck && npm test && npm run build
```

`.github/workflows/checks.yml` runs the watch tests, MCP stdio eval and four trace replays on pushes and pull requests.

## Current limitations

- `check_bid_deadline` accepts only 1-8 caller-supplied plain-text pages of 1-8000 characters, uses local extraction rules, returns page numbers relative to supplied pages, and does not fetch documents or call a model (`backend/tender_mcp.py`). `list_open_reviews` is read-only; closing a review uses the CLI `resolve` command.
- The watch queries TED for Italian `cn-standard` notices, caps at 3 notices, and uses a fixed staffing/reception/on-site services prompt; it needs TED network access and one of Codex CLI login, Anthropic credentials, or local Ollama (`backend/tender_ai/watch/daily.py`, `models.py`).
- Hosted watch execution is gated by `vars.TENDER_HOSTED_WATCH == 'true'` and stores `watch.sqlite3` in Actions cache; cache eviction starts a fresh ledger, and hosted/local ledgers are independent (`.github/workflows/daily-watch.yml`).
- Fresh Codex/Claude/Ollama model evaluations are not run in offline CI; the committed Codex and Ollama scorecards cover three synthetic cases each. The post-edit hook has no test in the repo.
- No login and one local user; hosting is not started; the answer key was AI-written and not human-checked, so benchmark percentages are estimates; LLM reading is unmeasured; reminders are in-app only; many buyer sites refuse tools or answer only in Italy (`backend/docs/project-status.md`).
- The README previously said the first MCP implementation returned a plain dictionary; the pre-fix commit is not present in git history (NOT EVIDENCED).

See [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) for the full evidence-based walkthrough, tests, failure cases and next steps, and [backend/docs/project-status.md](backend/docs/project-status.md) for project-wide status.
