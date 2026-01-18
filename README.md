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
