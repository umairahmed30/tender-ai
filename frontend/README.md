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
| `/` | Search, filter and sort tenders. As a list or cards. The filters are in the address, so a link keeps them. |
| `/tenders/[id]` | One tender: summary, first rules, deadline changes, your bid and the buyer. |
| `/tenders/[id]/requirements` | Key facts and rules beside their page. Mark each as verified or wrong, record the buyer's answer, or download the list. |
| `/tenders/[id]/files` | Read the saved files and add more. |
| `/tenders/[id]/questions` | Ask the documents. The page behind the answer opens beside it. |
| `/updates` | What's new: tenders that fit your company, moved deadlines and the daily update. |
| `/documents` | Open tenders without documents: why, the buyer's page, and a place to drop the files. |
| `/bids` | The tenders you follow, as a board or a list, with status, notes and changes to confirm. |
| `/labels` | Check the benchmark labels by hand. Linked at the bottom of every page. |
| `/company` | The company form and the tenders that fit, grouped by result. |

## Code

- `app/` holds the pages, and `app/api/` passes searches, questions and files on to the Python API.
- `components/` holds the parts of the pages: `layout` (top bar), `ui` (small shared parts), `tenders` (lists),
  `review` (documents, requirements and questions of one tender), `bids` and `company`.
- `lib/` holds the API calls, the form logic and the formatting.
- The kinds of work in the form come from `backend/tender_ai/api/catalogue.json`.

## Look

- All colors are at the top of `app/globals.css`. Use their names everywhere else.
- Dark green is the frame: the top bar and the current screen in the dock. Green is for main buttons, links
  and sources. Gold marks: the current page, counts and quoted words. Green, amber and red also say good,
  look at this, and problem, and then always come with a word or an icon.
- Text of the buyer is set in a serif with a gold line, so it never looks like our own words.
- Inside a tender, the dock at the bottom holds its four screens.
- Fonts are Inter and Roboto Mono, stored in `app/fonts/`. Icons come from `lucide-react`.

## Check

```bash
npm run lint
npm run typecheck
npm test
npm run build
```
