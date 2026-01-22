# Tender AI

Tender AI helps a company bid for Italian public tenders. It finds new tenders, downloads the
buyer's documents, picks out deadlines, amounts and rules with the page that proves each one, and
shows which tenders fit your company. Everything runs on your own computer.

A person must check every deadline, amount and requirement before bidding.

## The two folders

```text
tender-ai/
├── backend/     Python: collects tenders, reads documents, serves the data
└── frontend/    Next.js: the web app
```

```text
backend/
├── tender.py            starts every command
├── tender_ai/
│   ├── ted/             1. gets the notices from TED, the EU procurement journal
│   ├── anac/               and the smaller ones from ANAC, the national register
│   ├── collector/       2. visits the buyers' websites and downloads the documents
│   ├── documents/       3. turns PDFs, scans and Office files into numbered pages
│   ├── extraction/      4. finds dates, amounts, codes, requirements and penalties
│   ├── matching/        5. compares each tender with a company
│   ├── rag/             6. answers questions with quotations from the pages
│   ├── ai/              the small AI model that runs on this computer
│   ├── hybrid/          a second reading by an LLM, not used by the app yet
│   ├── services/        what the web app needs: daily update, bids, checks, history
│   ├── api/             the addresses that the web app calls
│   ├── database/        SQLite tables
│   ├── evaluation/      measures how good the results are
│   ├── core/            paths and settings
│   └── cli.py           list of the commands
├── tests/
├── benchmarks/          answer keys for the measurements
├── docs/                more detailed guides
└── data/                your database and documents, never in Git

frontend/
├── app/                 the pages, one folder for each address
├── components/          parts of the pages: layout, ui, tenders, review, bids, company
├── lib/                 calls to the backend, wording and small logic
└── tests/
```

## First setup

You need Python 3.11 or newer and Node.js 20.9 or newer.

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

# For PDFs, scans and Office files
sudo apt install poppler-utils tesseract-ocr tesseract-ocr-ita \
  tesseract-ocr-eng tesseract-ocr-osd libreoffice openssl

# For questions about documents (optional)
.venv/bin/python -m pip install -r requirements-ai.txt
.venv/bin/python tender.py setup-ai
```

## Every day

Run all commands from the `backend` folder.

| Command | What it does |
| --- | --- |
| `.venv/bin/python tender.py start` | Opens the app at http://127.0.0.1:3000. Ctrl+C stops it |
| `.venv/bin/python tender.py refresh` | Gets new tenders, moved deadlines and documents. The button "Update now" does the same |
| `.venv/bin/python tender.py schedule --at 08:00` | Runs the update every morning |
| `.venv/bin/python tender.py --help` | Lists all commands |

## Before a commit

```bash
cd backend
.venv/bin/python -m pip install ruff==0.14.10
.venv/bin/python -m unittest discover -s tests
.venv/bin/ruff check . && .venv/bin/ruff format --check .

cd ../frontend
npm run lint && npm run typecheck && npm test && npm run build
```

Work goes from a `feature/…` branch to `develop`, then `master`, then `production`.

## Daily tender watch

The watch answers a morning triage question for a bidder interested in staffing, reception and on-site services. Of three recent Italian contract notices, which one deserves a person's attention today, and what deadline information still needs checking?

[Read the trace of a live run](examples/daily-watch/live-run.jsonl). The scout inspected notice 903543-2026 and handed it to a reviewer. The reviewer queried the lot dates and found two entries for 5 February 2027. The source gave a timezone offset without a submission hour. The assistant recorded a task to verify the time and applicable lot. [Open the source notice](https://ted.europa.eu/en/notice/-/detail/903543-2026).

### Inspect a run in two minutes

Two recorded Codex runs sampled live TED data on 28 December 2026. The [first trace](examples/daily-watch/stateful-run.jsonl) selected a Frosinone services tender. The [second trace](examples/daily-watch/next-run.jsonl) selected a custodial-services tender. Both contain the actual candidate set, tool calls, observations and final disposition. Each source supplied a date that still needed a human check for the submission hour.

A [macOS scheduler verification run](examples/daily-watch/scheduled-run.jsonl) encountered a different outcome later the same day. Of three notices fetched, the ledger filtered out one previously processed notice. The scout inspected the remaining two, dismissed both as unrelated work and left the human review queue unchanged.

On 29 December 2026 the same macOS schedule ran against live TED data using Qwen 2.5 3B through Ollama. The model reviewed the three candidate titles and found no match for the bidder profile. This run used local inference and exited successfully. [Ollama scheduler trace](examples/daily-watch/ollama-scheduled-run.jsonl)

Run the commands below from the repo root on macOS or Linux using Python 3.11+. The replay uses the recorded model choices and public inputs, runs the current harness, and checks its tool sequence, final result and persisted queue entry. After dependency installation it works offline.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-agent.txt
.venv/bin/python evals/replay_watch.py
.venv/bin/python evals/replay_watch.py examples/daily-watch/next-run.jsonl
.venv/bin/python evals/replay_watch.py examples/daily-watch/scheduled-run.jsonl
.venv/bin/python evals/replay_watch.py examples/daily-watch/ollama-scheduled-run.jsonl
```

### Measure fresh agent decisions

The [labeled cases](evals/watch_cases.json) cover selecting a relevant contract, escalating conflicting lot deadlines and dismissing an irrelevant feed. The [saved scorecard](examples/daily-watch/model-scorecard.json) records one live Codex evaluation on these synthetic inputs. It passed all three cases across 13 model decisions. The grader checks the selected notice, disposition, raw evidence, persisted queue and first reviewer decision. A guard correcting an incorrect model answer still counts as a model failure.

To run a fresh evaluation with your configured account:

```bash
.venv/bin/python evals/model_watch.py --backend codex
```

[The local Qwen 2.5 scorecard](examples/daily-watch/ollama-scorecard.json) records three passing cases using Ollama on macOS. The same command accepts `--backend claude` or `--backend ollama`. Each evaluation uses an isolated ledger per case and writes the scorecard and traces under `data/model-evals/`. Hosted backends use the selected account's quota. Ollama runs locally. The regular CI checks run offline.

### Operate the watch

```bash
.venv/bin/python src/daily_watch.py --backend codex
.venv/bin/python src/daily_watch.py queue
.venv/bin/python src/daily_watch.py status --days 7
```

Use a signed-in Codex CLI, or set `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` and choose `--backend claude`. The [watch](backend/tender_ai/watch/daily.py) samples three recent Italian contract notices per run. It filters previously processed evidence, gives the scout the remaining candidates and lets it choose which to inspect. The reviewer gets the selected notice and independently reads its lot dates. A conflicting or malformed date triggers a correction opportunity. If the second decision still lacks support, the harness queues manual review. Every decision is bounded by the number of candidates and a fixed set of actions.

For local inference without API credits, start Ollama and download the model once. The TED search still uses the internet. On the verification Mac, a per-user launchd job runs the Ollama command below at 09:00 local time while the user is logged in.

```bash
ollama pull qwen2.5:3b
.venv/bin/python evals/model_watch.py --backend ollama
.venv/bin/python src/daily_watch.py --backend ollama
```

Set `TENDER_OLLAMA_MODEL` to an installed tag to evaluate another model. The adapter sends a JSON schema to Ollama on localhost. The same harness checks the selected action and its evidence. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

The [SQLite ledger](backend/tender_ai/watch/ledger.py) keeps the latest disposition for each notice and the review history. A changed title, buyer or raw lot dates can reopen a notice. A successful handoff leaves the other candidates eligible the next time TED returns them. Trace files under `data/watch/` also capture failures. Retrying a failed model decision starts from the last committed ledger state. A concurrent writer receives a busy error and can retry when the active run finishes.

The status command groups completed, failed and interrupted attempts by UTC day. Multiple completions on one date count as one day of operation.

After checking the official source, set `NOTICE` and `RUN_ID` to the values shown in the queue and record what you verified:

```bash
.venv/bin/python src/daily_watch.py resolve "$NOTICE" "$RUN_ID" --note "Checked lot 1 against the buyer's notice"
```

The [daily workflow](.github/workflows/daily-watch.yml) is configured for 06:17 UTC. To opt in to hosted execution, place the workflow on the default branch, enable Actions, set repository variable `TENDER_HOSTED_WATCH` to `true`, and configure repository secret `ANTHROPIC_API_KEY` and variable `ANTHROPIC_MODEL`. It restores the latest cached ledger and archives run files and the database for 30 days. Cache eviction starts a fresh ledger. Keep a persistent local `--output` directory for a long-lived human review queue. Hosted and local ledgers are independent.

## How I build with agents

A bidder asks “When is my bid due?” A clarification date can look like the answer, and two pages can give different submission dates. The [agent workflow](.claude/skills/tender-change/SKILL.md) starts with examples of both failures. The implementer owns the change and a [read-only reviewer](.claude/agents/evidence-reviewer.md) traces each answer back to the passage that supports it.

**Try the acceptance check.** From the repo root on macOS or Linux, run:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-agent.txt
.venv/bin/python evals/test_deadline_mcp.py -v
.venv/bin/python -m unittest discover -s backend/tests -p 'test_*watch*.py' -v
```

The [eval](evals/test_deadline_mcp.py) starts the configured MCP subprocess, discovers its tool and checks eight inputs. With a clarification date on page 1 and “Bid deadline 19/03/2027 at 14:30” on page 2, the expected answer is `2027-03-19 14:30`, supported by the passage on page 2. Add a different bid deadline and the tool returns both citations with a review decision. Page numbers are relative to the pages supplied by the caller.

The MCP server also exposes `list_open_reviews`. It reads the same queue as the CLI. Ask an agent “Which tender needs me to verify its deadline?” and follow the source link it returns. A separate stdio check opens a seeded queue, resolves the item through the human review operation and confirms the client sees it disappear.

A [Claude Code post-edit hook](.claude/hooks/check_agent_change.py) selects offline checks by changed path. Edits to the ledger run both the watch regressions and the MCP contract. The [team skill](.claude/skills/tender-change/SKILL.md) and [review agent](.claude/agents/evidence-reviewer.md) cover the handoff from a bidder's example through source verification. CI runs the recorded watch replays alongside the unit and MCP suites.

**A failure this caught.** The first implementation returned a plain Python dictionary. Calling the function directly produced the expected dates. Over stdio, the SDK client received no structured result. The [server](backend/tender_mcp.py) now declares a typed output model, and the eval checks the actual client response, including evidence text and page number. [CI](.github/workflows/checks.yml) runs the same commands for pushes and pull requests.

**Use it in Claude Code.** Start Claude Code from the repo root after installing the dependencies above. Enable the project server from [.mcp.json](.mcp.json) when prompted. Ask Claude to call `check_bid_deadline` with the two example pages above, or invoke the engineering workflow with `/tender-change Review how the deadline tool handles an amendment with a later submission date`. The tool accepts caller-supplied text and runs the existing extraction rules locally. The backend CLI also supports full documents and optional model-assisted extraction.

## Read more

| Guide | Content |
| --- | --- |
| [Project status](backend/docs/project-status.md) | What works, how well, and what is missing |
| [How it works](backend/docs/how-it-works.md) | The steps from notice to answer, and where to change what |
| [Collecting documents](backend/docs/collecting.md) | Kinds of websites, updates and backups |
| [API](backend/docs/api.md) | Addresses of the backend and settings |
| [Rules and an LLM](backend/docs/hybrid.md) | The comparison that still has to be run |
| [Answer key](backend/benchmarks/labels/README.md) | How the labels are written and checked |
| [Web app](frontend/README.md) | Pages, code and look |
