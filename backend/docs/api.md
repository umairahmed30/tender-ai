# HTTP API

Start the local API from the `backend` folder:

```bash
.venv/bin/python tender.py serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` for interactive OpenAPI documentation or
`/openapi.json` for the schema. The API reads the same SQLite database and
saved documents as the CLI. The web app in [frontend/](../../frontend/README.md)
uses it.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | API metadata and links (`health`, `docs`) |
| `GET` | `/health` | Service status, notice/index counts and local AI availability |
| `GET` | `/tenders` | Paginated notice search (`q`, `status`, `source`, `limit`, `offset`) |
| `GET` | `/tenders/{tender_id}` | Notice detail with saved documents and index coverage |
| `GET` | `/catalogue` | Kinds of work, regions and certificates for the company form |
| `POST` | `/match` | Rank notices against an inline company profile |
| `POST` | `/tenders/{tender_id}/questions` | Cited answer or refusal about saved documents |
| `GET` | `/missing` | Open tenders without buyer documents, with the reason. `group=person` or `group=update` |
| `POST` | `/tenders/{tender_id}/documents` | Add a document by hand |
| `POST` | `/tenders/{tender_id}/documents/read` | Read saved files that have no stored text |
| `DELETE` | `/tenders/{tender_id}/documents/{name}` | Remove a document added by hand |
| `GET` | `/companies` | Saved companies with their number of unread changes |
| `POST` | `/companies` | Save a company (`{"profile": …}`) |
| `PUT`, `DELETE` | `/companies/{number}` | Change or delete a saved company |
| `GET` | `/alerts` | What is new for every saved company (`days`) |
| `POST` | `/companies/{number}/seen` | Mark changes as read (`{"until": "2026-12-28 08:00"}`) |
| `GET` | `/bids` | Tenders you follow, with status, notes and unconfirmed changes |
| `PUT` | `/bids/{tender_id}` | Follow a tender or change it (`{"status": "preparing", "notes": "…"}`) |
| `DELETE` | `/bids/{tender_id}` | Stop following a tender and delete its notes |
| `POST` | `/bids/{tender_id}/seen` | Confirm a moved deadline and new documents |
| `GET` | `/labels` | How many benchmark labels a person has checked |
| `GET`, `PUT` | `/labels/{set}/{tender_id}/{field}` | One label with the pages to look at, or its answer |
| `GET` | `/labels/{set}/{tender_id}/{field}/marks` | Position of the value on a page |
| `PUT` | `/tenders/{tender_id}/checks/{key}` | Save what a person decided about a fact or rule: `{"result": "verified" / "wrong" / "settled", "note": ""}` |
| `DELETE` | `/tenders/{tender_id}/checks/{key}` | Take a decision back |
| `GET` | `/tenders/{tender_id}/documents/{name}/pages/{page}` | One PDF page as a picture |
| `GET` | `/tenders/{tender_id}/documents/{name}/pages/{page}/view?quote=…` | Saved text of a page, and where a quotation stands on its picture |
| `GET` | `/unread` | Numbers shown in the menu |
| `GET` | `/updates` | New tenders, moved deadlines and the last update |
| `POST` | `/updates/run` | Start an update |
| `POST` | `/updates/stop` | End the running update. What it finished stays saved |

### List and inspect notices

```bash
curl -s 'http://127.0.0.1:8000/tenders?q=ristorazione&limit=5'
curl -s http://127.0.0.1:8000/tenders/857524-2026
```

`GET /tenders` accepts `q` (searches ID, CIG, title, buyer, CPV, place of
performance), `status` (download status), `source` (`ted` or `anac`), `limit` (1–100, default 20) and
`offset`. The detail endpoint returns filenames, file types and cached page/chunk
counts, never full local paths.

### Match a company profile

```bash
curl -s -X POST http://127.0.0.1:8000/match \
  -H 'Content-Type: application/json' \
  -d "{\"profile\": $(cat examples/company.json), \"today\": \"2026-12-17\"}"
```

The request accepts `profile` (required), `today` (`YYYY-MM-DD`), `tender_id`,
`include_all`, `decisions` and `limit` (0 returns all). `decisions` lists the
decisions to return, such as `["shortlist", "outside_region"]`, and overrides
`include_all`. Documents of rejected tenders are read only when `reject` is
requested, because reading them all is slow. Results use the same scores,
decisions, cited signals and summary counts as `tender.py match --format json`.
Invalid profiles return `422`; an unknown `tender_id` returns `404`.

The kinds of work in the company form, with their CPV codes and Italian title
words, are listed in `tender_ai/api/catalogue.json`. Edit that file to add or
change one.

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

### Add documents by hand

```bash
curl -s -X POST 'http://127.0.0.1:8000/tenders/857524-2026/documents?name=disciplinare.pdf' \
  -H 'Content-Type: application/octet-stream' --data-binary @disciplinare.pdf
```

The request body is one file of up to 100 MB: PDF, Word, Excel, OpenDocument,
RTF, XML, text, `.p7m` or a ZIP. The answer lists the files saved and any left
out of a ZIP. Reading starts in the background. `GET /tenders/{tender_id}` shows
`reading`, `unread_documents` and `reading_problems`. A file that cannot be
opened is removed again.

`POST /tenders/{tender_id}/documents/read` reads saved files without stored text.
`DELETE /tenders/{tender_id}/documents/{name}` removes a file added by hand;
collected files cannot be removed.

### See and start updates

`GET /updates?days=7` returns the number of open tenders added in that period,
the officially moved deadlines, the last finished update and whether one is
running, with its current step in `progress`. `POST /updates/run` starts one. `GET /tenders?added_since=YYYY-MM-DD`
lists the new tenders.

The `POST` requests in these two sections only accept the content types shown
(`application/json` for the ones without a file), so that other websites open in
the same browser cannot send them.

## Configuration and safety

- `TENDER_API_HOST` / `TENDER_API_PORT` set the defaults for `serve`.
- If `TENDER_API_KEY` is set, every endpoint except `/` and `/health` requires the same
  value in the `X-API-Key` header (`401` otherwise).
- `TENDER_CORS_ORIGINS` is an optional comma-separated allowlist for browser
  clients, for example `http://localhost:3000`.
- Responses never invent evidence. Matching keeps per-signal evidence, QA keeps
  source file/page citations, and weak QA evidence returns a refusal with no
  citations.
- Database failures return `503` without exposing local paths or stack traces.

Settings are read from `.env` in the `backend` folder. `.env.example` lists all of them. A variable
that is already set in the terminal wins. `TENDER_DATA_DIR` selects another data folder.

## Names in the history

Send `X-Person` with a URL-encoded name to write it beside a check, a bid change or a file. The API
does not verify the name. `activity` in `GET /tenders/{tender_id}` returns the entries, newest first.
