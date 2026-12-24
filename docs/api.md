# HTTP API

Start the local API from the project root:

```bash
.venv/bin/python src/tender.py serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/ui` for the local browser workspace,
`http://127.0.0.1:8000/docs` for interactive OpenAPI documentation or
`/openapi.json` for the schema. The API reads the same SQLite database and
saved documents as the CLI.

## Browser workspace

The `/ui` page is a dependency-free local workspace served by the API itself
with no build step or external assets. It has two views:

- **Tenders** — search and filter notices, inspect saved documents and index
  coverage, and ask questions with displayed page citations and passages.
- **Match profile** — edit a JSON profile, screen the saved notices and inspect
  per-signal evidence, scores and decisions.

If `TENDER_API_KEY` is set, enter it in the header field; it is sent as
`X-API-Key` and kept in browser storage. The UI assets themselves are public so
the page can load before a key is entered; the API routes remain protected.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | API metadata and links (`ui`, `health`, `docs`) |
| `GET` | `/ui` | Local browser workspace (HTML/CSS/JS assets) |
| `GET` | `/health` | Service status, notice/index counts and local AI availability |
| `GET` | `/tenders` | Paginated notice search (`q`, `status`, `limit`, `offset`) |
| `GET` | `/tenders/{tender_id}` | Notice detail with saved documents and index coverage |
| `POST` | `/match` | Rank notices against an inline company profile |
| `POST` | `/tenders/{tender_id}/questions` | Cited answer or refusal about saved documents |

### List and inspect notices

```bash
curl -s 'http://127.0.0.1:8000/tenders?q=ristorazione&limit=5'
curl -s http://127.0.0.1:8000/tenders/857524-2026
```

`GET /tenders` accepts `q` (searches ID, title, buyer, CPV, place of
performance), `status` (download status), `limit` (1–100, default 20) and
`offset`. The detail endpoint returns filenames, file types and cached page/chunk
counts, never full local paths.

### Match a company profile

```bash
curl -s -X POST http://127.0.0.1:8000/match \
  -H 'Content-Type: application/json' \
  -d "{\"profile\": $(cat profiles/example-staffing.json), \"today\": \"2026-12-17\"}"
```

The request accepts `profile` (required), `today` (`YYYY-MM-DD`), `tender_id`,
`include_all` and `limit` (0 returns all). Results use the same scores,
decisions, cited signals and summary counts as `src/tender.py match --format json`.
Invalid profiles return `422`; an unknown `tender_id` returns `404`.

### Ask a cited question

```bash
curl -s -X POST http://127.0.0.1:8000/tenders/857524-2026/questions \
  -H 'Content-Type: application/json' \
  -d '{"question": "What is the bid submission deadline?"}'
```

The request accepts `question` (required), `top_k` (1–25, default 10),
`min_score` (0–1, default 0.25), `use_llm` and `refresh`. On first use it
extracts the tender's supported saved documents and builds the local embedding
index if needed. Answers are extractive quotations with page citations by
default, or an explicit refusal when evidence is weak. `use_llm` requires the
optional LLM settings (`TENDER_LLM_API_KEY`, `TENDER_LLM_MODEL`,
`TENDER_LLM_BASE_URL`) and falls back to extracts if a valid citation is missing.

The local AI extra (`requirements-ai.txt`) and model (`setup-ai`) are required
for this endpoint. Without them it returns `503`. A tender without readable
supported documents returns `409`; an unknown tender returns `404`.

## Configuration and safety

- `TENDER_API_HOST` / `TENDER_API_PORT` set the defaults for `serve`.
- If `TENDER_API_KEY` is set, every endpoint except `/health` requires the same
  value in the `X-API-Key` header (`401` otherwise).
- `TENDER_CORS_ORIGINS` is an optional comma-separated allowlist for browser
  clients, for example `http://localhost:3000`.
- Responses never invent evidence. Matching keeps per-signal evidence, QA keeps
  source file/page citations, and weak QA evidence returns a refusal with no
  citations.
- Database failures return `503` without exposing local paths or stack traces.
