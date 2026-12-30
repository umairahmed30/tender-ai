# Project status

Last updated: 30 December 2026.

## What works

| Part | State | Main gap |
| --- | --- | --- |
| Notices from TED and ANAC | Working, with moved deadlines and a daily update. 737 open tenders came from ANAC on 29 December | The search of ANAC is not a documented service |
| Buyer documents | Several kinds of portals, found by CIG or title, plus files added by hand | Many sites refuse tools or answer only in Italy |
| Reading documents | PDF, scans, Office, XML, text, `.p7m`, ZIP | Scans need a human check |
| Requirements and penalties | About 90% of stated values found | The answer key is a draft |
| Checking by a person | Verify, mark as wrong, or record the buyer's answer, with a history | No login, so names are not proven |
| Company matching | Working, explains every result, with the score in the tender list. Turnover, similar work and certificates are compared with the company records, with both sources shown | Registrations and insurance are left to a person |
| Winner and lots | Method, points and lot amounts with their page | Points of single criteria are left out |
| Bid check | Shows what is missing, needs review or does not fit together, with a CSV file | Never says that a bid may be sent |
| Market | Winners, buyers, prices, contracts that end, market surveys and plans, each with its public notice | Only the saved notices count. The end of a contract is known from TED only |
| Bid checklist | Tasks from the requirements and the usual steps, with a person, a date, a status and notes | Reminders 7, 3 and 1 days before the deadline show only inside the app |
| Questions | Working with quotations | Questions about the subject can pick a general clause |
| LLM reading beside the rules | Built and tested without a real model | Not measured, needs a key |
| Web app | Working on desktop and phone | One user, no login |
| Hosting | Not started | Runs only on this computer |

## How good the results are

| Check | Result | Note |
| --- | --- | --- |
| Requirements and penalties, sets `unseen`, `new`, `fresh` | **87/97 values (90%)**, 39/39 blanks | Fairest estimate: 34 notices never used for writing rules |
| All seven fields, 33 tenders of the same sets | **147/176 values (84%)**, 54/54 blanks | Rules only. The contract value is weakest, 19/32 |
| Matching | 11/11 | Small set used during development |
| Questions | 39/39 | Small set used during development, seven tenders. Last run on 24 December |

An AI model wrote the answer key and no person has checked it yet, so these numbers are estimates.
The LLM reading has not been measured. Do not claim that it improves anything.

```bash
.venv/bin/python tender.py benchmark-requirements --cases benchmarks/labels/unseen.json
.venv/bin/python tender.py benchmark-hybrid --baseline
.venv/bin/python tender.py benchmark-matching
.venv/bin/python tender.py benchmark-rag
```

## What is missing

1. **First complete update.** About 1,000 open tenders still wait for their first visit. Press "Update now"
   and let it work for some hours, then look at "Files to add".
2. **A full year of past results.** Each update reads the newest days and goes about a week further back, so a
   year needs some 50 updates. Direct awards below the limit, about 7,000 a day, are left out.
3. **A checked answer key.** Open http://127.0.0.1:3000/labels and start with `unseen`. An Italian speaker
   should answer the 20 at the bottom.
4. **The LLM comparison.** It needs a key in `.env` and one run of `benchmark-hybrid`, see [hybrid.md](hybrid.md).
5. **Company records.** Requirements can only be compared when turnover, certificates and past contracts are filled in.
6. **Messages.** News is shown in the web app only, there is no email.
7. **Use by other people.** This needs logins, hosting and a shared database.

### Why documents are missing

598 buyers were visited on 29 December, from a computer in Pakistan. After that, the search by CIG was added.

| Result | Tenders |
| --- | --- |
| Documents saved | 137 |
| The site did not answer, such as maggiolicloud.it and START Toscana | 196 |
| The site closed the connection, had too many requests or was broken. Tried again later | 92 |
| The site refuses tools or checks for a person | 65 |
| No public files yet, or the tender was not found | 108 |

A computer in Italy is the next big step: many of these sites only answer there.

## Rules for working on it

- Every value needs a file, page and quotation, or a named field of the notice.
- Never change a rule because of `heldout.json`, `fresh.json`, `new.json` or `unseen.json`. Use `tune.json`
  or newly collected tenders.
- The collector says who it is, follows robots.txt, and does not get around logins, captchas or bot checks.
- Tests use no network.
- `data/` is private. Do not write to the database while an update runs.
- Do not commit or push unless the owner asks. Branches named `backup/*` stay local.
