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
| `GET` | `/tenders` | Paginated notice search (`q`, `region`, `kind`, `company` and more, see below) |
| `GET` | `/tenders/{tender_id}` | Notice detail with saved documents and index coverage |
| `GET` | `/today` | Numbers of the home page: open tenders and what closes on each of the next 14 days |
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
| `GET` | `/tenders/{id}/bid-check` | What a bid still needs and what does not fit together, with sources (`company`) |
| `GET` | `/tasks` | Open tasks of all running bids, late ones marked |
| `GET` | `/market` | Who wins and who buys, from the saved results (`work`, `company`, `region`, `months`) |
| `GET` | `/market/awards` | Results of one `buyer` or one `winner` |
| `GET` | `/market/ending` | Contracts that end soon (`within` months) |
| `GET` | `/market/early` | Market surveys and plans (`kind`) |
| `GET` | `/alerts` | What is new for every saved company (`days`) |
| `POST` | `/companies/{number}/seen` | Mark changes as read (`{"until": "2026-12-28 08:00"}`) |
| `GET` | `/bids` | Tenders you follow, with status, notes and unconfirmed changes |
| `PUT` | `/bids/{tender_id}` | Follow a tender or change it (`{"status": "preparing", "notes": "…"}`) |
| `DELETE` | `/bids/{tender_id}` | Stop following a tender and delete its notes |
| `POST` | `/bids/{tender_id}/seen` | Confirm a moved deadline and new documents |
| `POST` | `/bids/{tender_id}/tasks` | Add to the checklist: `{"tasks": [{"title": "…", "person": "Sara", "due": "2027-01-05"}]}` |
| `PUT`, `DELETE` | `/bids/{tender_id}/tasks/{number}` | Change a task (`{"done": true}`) or remove it |
| `GET` | `/reminders` | Bids still to be sent, 7, 3 and 1 days before their deadline |
| `DELETE` | `/reminders/{tender_id}` | Put the current reminder away. The next one still comes |
| `PUT`, `DELETE` | `/tenders/{tender_id}/hidden` | Leave a tender out of the lists, or show it again. Nothing is deleted |
| `GET` | `/marks?ids=…` | Conflicts and checks of several tenders whose documents were read |
| `GET`, `POST` | `/searches` | Kept searches, or keep one: `{"name": "…", "query": "region=ITC4"}` |
| `DELETE` | `/searches/{number}` | Delete a kept search |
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
`offset`. It also accepts:

| Filter | Meaning |
| --- | --- |
| `region` | NUTS code such as `ITC4` for Lombardia, or `none` for tenders that name no region |
| `kind` | `works`, `services` or `supplies`, from the main CPV code |
| `min_value`, `max_value` | Contract value in euros. Tenders without a value are left out |
| `hidden` | `with` (default), `without` or `only` the tenders that a person has hidden |
| `closes_from`, `closes_until` | First and last day of the deadline, such as `2027-01-11` |
| `company` | Number of a saved company. Every tender then has `fit`: a `decision` and a `score` from 0 to 100 |
| `fitting` | With `company`: only tenders that fit or need a check |
| `sort` | `published`, `deadline`, `value`, or `fit` with `company` |

The detail endpoint accepts `company` too, and then has the same `fit` with its reasons in `fit_signals`. It returns filenames, file types and cached page/chunk
counts, never full local paths.

### Company records and each rule

With `company`, the detail also has `checks`: every rule in the documents compared with the company data. Each has a
`status` (`pass`, `fail`, `review`, `unknown`), the reason, the file, page and quotation, and the company `records` it was
compared with. `pass` means that the stated figure is met according to the company data. It never means that the company
may bid. Missing data gives `unknown` or `review`. `/match` returns `rule_counts` for each tender, and `checks` when
`tender_id` is given.

A profile can hold `certifications` (names), `certificate_expiry` (`{name: "2027-06-30"}`), `certificate_details`
(`{name: {issuer, number, scope, issued, file}}`) and `past_contracts` (`title`, `ended` as a year, `amount_eur`, and
if known `buyer`, `start`, `end`, `services`, `cpv`, `file` and `role`: `sole`, `lead`, `member` or `subcontractor`).

### Winner, lots and bid check

The tender detail has `award` (method, points for quality and price, lowest score), `lots` (from the documents) and
`notice_lots` (from the official notice). `unclear` marks places where the documents differ. A fact in `facts` can have
`others`: more values that the documents give for the same thing.

`/tenders/{id}/bid-check` lists what the bid needs as `satisfied`, `missing` or `review`, and in `problems` what does not
fit together. It always has a `warning`, because it is no confirmation that a bid may be sent.

A task has a `status` (`todo`, `doing`, `waiting`, `done`) and `notes`. The database adds both columns to older
checklists by itself.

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
