# Tender AI frontend

A Next.js and TypeScript app for the Python API in the `backend` folder. It needs
Node 20.9 or newer.

## Run

From the `backend` folder, `.venv/bin/python tender.py start` starts the API and this
app together. To run them separately, use two terminals:

```bash
cd backend
.venv/bin/python tender.py serve
```

```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:3000. For a faster version, use `npm run build` and then
`npm start`.

Settings are optional. Copy `.env.example` to `.env.local` if the API runs at
another address or has `TENDER_API_KEY` set. The key stays on the Next.js
server, so anyone who can open this app can use the API through it. Both
commands listen only on your own computer.

## Pages

| Page | What it does |
| --- | --- |
| `/` | Today: what closes in the next 14 days, the best tenders for your company and what needs a look. Before the first tenders are saved, it shows three steps to get started. |
| `/tenders` | Search, filter and sort tenders, as a list or cards. The filters are in the address, so a link keeps them. Each active filter has a chip that removes it. A search can be saved, a tender hidden, and the list downloaded as CSV. |
| `/tenders/[id]` | One tender: the facts to decide on, conflicts, a short summary, your bid and its checklist, summary, first rules, deadline changes and the buyer. |
| `/tenders/[id]/requirements` | Key facts and rules beside their page. After each check the next one opens, and the last check can be undone. Keys: J, K, V, X, U. The list can be downloaded as CSV. |
| `/tenders/[id]/report` | One tender to print or save as PDF, with every rule and its source. |
| `/tenders/[id]/files` | Read the saved files and add more. |
| `/tenders/[id]/questions` | Ask the documents. The page behind the answer opens beside it. |
| `/updates` | What's new: tenders that fit your company, moved deadlines and the daily update. |
| `/documents` | Open tenders without documents: why, the buyer's page, and a place to drop the files. |
| `/bids` | The tenders you follow, as a board or a list, with status, notes and changes to confirm. |
| `/labels` | Check the benchmark labels by hand. For maintainers: the link at the bottom of the pages shows only with `TENDER_SHOW_LABELS=1`. |
| `/company` | The company form and the tenders that fit, grouped by result. |

## Code

- `app/` holds the pages, and `app/api/` passes searches, questions and files on to the Python API.
- `components/` holds the parts of the pages: `layout` (top bar), `ui` (small shared parts), `tenders` (lists),
  `review` (documents, requirements and questions of one tender), `today`, `bids` and `company`.
- `lib/` holds the API calls, the form logic and the formatting.
- The kinds of work in the form come from `backend/tender_ai/api/catalogue.json`.

## Languages

The app is in English and Italian. The first visit follows the language of the browser, and the EN / IT
switch in the top bar keeps another choice in a cookie. Titles and quotes of the tenders stay Italian.

- In the code the English text is the key: `t("Save notes")`, with `{0}` for a name, a date or an amount.
- `lib/i18n/it.ts` holds the Italian texts, also those of the Python server. Correct a sentence there.
- `lib/i18n/it-server.ts` translates texts of the server with an amount or a name inside.
- `tests/i18n.test.ts` fails when a text has no Italian version.
- Notes, own tasks and names of people are never translated. The database keeps the English texts.

## Look

- All colors are at the top of `app/globals.css`. Use their names everywhere else.
- Dark green is the frame: the top bar and the current screen in the dock. Green is for main buttons, links
  and sources. Gold marks: the current page, counts and quoted words. Green, amber and red also say good,
  look at this, and problem, and then always come with a word or an icon.
- Works, services and supplies each have one color and icon, in lists and in the chart.
- A row has at most three tags: fit, bid status and a moved deadline. Everything else is quiet text.
- `announce()` in `lib/announce.ts` confirms a saved change. Problems are shown beside the control.
- Text of the buyer is set in a serif with a gold line, so it never looks like our own words.
- Inside a tender, the dock at the bottom holds its four screens.
- Fonts are Inter and Roboto Mono, stored in `app/fonts/`. Icons come from `lucide-react`.

The sun and moon button in the top bar changes between light and dark. The choice is kept in a cookie, and the
app starts light. The dark colors stand under the light ones in `globals.css`. Paper and document pages stay white.

## Check

```bash
npm run lint
npm run typecheck
npm test
npm run build
```
