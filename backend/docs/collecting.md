# Collecting tenders and documents

Run the commands from the `backend` folder.
These commands make network requests and write to the selected data directory.

```bash
.venv/bin/python tender.py collect --limit 5
.venv/bin/python tender.py collect --tender-id 857524-2026
.venv/bin/python tender.py check-documents
```

The collector combines queued notices with recent Italian TED notices.
It saves raw search results before inserting new publication numbers into SQLite.
It then follows buyer links, tries the TED notice for missing links and
records unresolved portals for review. Inspect data/document_coverage.csv and
the attachment inventories under data/docs before assuming a file set is complete.

## Update every day

```bash
.venv/bin/python tender.py refresh
.venv/bin/python tender.py schedule --at 08:00
```

An update takes up to about 40 minutes when a lot is new, and less on other days. An update started from the
web app runs in the background, also after you close the app. The button "Stop the update" on the page
"What's new" ends it. Finished visits are kept, and the next update goes on from there.

`refresh` runs the whole update once: it saves new open tenders, follows moved
deadlines, collects documents, retries a few earlier problems, checks buyers for
changed files and reads the text of new documents. It starts with a backup and
ends by preparing rules and answers, so searches and questions are quick. A failed
step is reported and does not stop the others. Only one update runs at a time.

The long steps have a time limit. Tenders that fit a saved company and bids under "My bids" come first, then the
closest deadlines. What is left waits for the next update. The first updates therefore do not have every document yet: run a few of them, or one every day.

| Step | Limit | What is left |
| --- | --- | --- |
| Tenders on ANAC | 5 minutes | Older weeks. The newest one is always read first |
| Collecting documents | 10 minutes | Mostly tenders of a few large, slow providers |
| Retrying earlier problems | 2 minutes | Those that waited longest come first next time |
| Checking buyers for changes | 5 minutes | Bids, moved deadlines and closing tenders come first |
| Reading documents | 8 minutes after collecting | Read during the next update |
| Preparing answers | 3 minutes | The first question about such a tender takes longer |

Documents are read in the background while buyers are visited, one to four tenders at a time, depending on the free memory, and their rules are found
at once. The log says when a person stopped an update. If one ended by itself, the next one says so and at which
step, and leaves the documents that were open then to the end.

A site that answers "too many requests" or hangs up is left alone for a while. After that, the time between two
requests starts at 4 seconds and doubles when it complains again, up to 8 seconds.

Up to twenty providers are visited at once, but never two tenders of the same provider. A site that does not
answer from this computer is tried again after three days. Bids under "My bids" and
tenders with a new official deadline are checked for changed files in every update, those that close within 7 days
once a day, and the others every three days. TED is asked about every tender until 7 days after its deadline. ANAC
tells about its own tenders when a correction is published. The limits are at the top of
`services/daily_update.py` and `collector/batch.py`.

`schedule` makes Linux run it every day through a systemd user timer. If the
computer is off at that time, the update runs when you next log in. Turn it off
with `schedule --off`. Without systemd, keep `refresh --daily` running instead.
The web app shows the result under "What's new" and can also start an update,
which writes to `data/refresh.log`.

## News for saved companies

After each update every saved company is matched again and compared with the time
before. Only changes are reported: a new tender that fits, a moved deadline or new
documents. Tenders that already fit when a company is saved or changed are not
news. Save companies on the "My company" page and read the news under "What's new".

## Backups

Each update first copies the database to `data/backups/`, at most once a day, and
keeps the newest three copies.

```bash
.venv/bin/python tender.py backup
.venv/bin/python tender.py backup --list
.venv/bin/python tender.py backup --restore tenders-2026-12-28.db
```

A restore first saves the current content as `before-restore.db`. Do not copy a
backup over `tenders.db` by hand: SQLite keeps recent changes in
`tenders.db-wal` next to it. Buyer files in `data/docs/` are not in the backup.
The copies are on the same disk, so keep one elsewhere too.

## Where the notices come from

```bash
.venv/bin/python tender.py notices --add 3000
.venv/bin/python tender.py anac
.venv/bin/python tender.py collect --pending-only --limit 100
```

**TED** has the tenders above the EU limits. `notices` reads its public API and stores the current deadline
and time, value, duration, requirements and every earlier deadline of the same procedure. `--add` first
saves new open tenders, one for each procedure.

**ANAC** keeps the national register, where every Italian tender is published. `anac` reads the search of
`pubblicitalegale.anticorruzione.it`, one page a second, and saves only open tenders that TED does not have.
The first run looks back 90 days, later ones start 7 days before the last day that was read.
It reads one week at a time and saves each week at once. If ANAC stops answering, the next update goes on from there.

| About ANAC | What the program does |
| --- | --- |
| A tender has no TED number | It goes by its CIG, the Italian code, such as `BE7D92CB16` |
| It is also on TED | It is left out. If TED publishes it later, only the first one is shown |
| Words where TED has codes | `anac/cpv.csv` and `anac/places.csv` turn them into CPV and NUTS codes |
| The contract duration has no unit | It is left out, because 36 can mean days, months or years |
| Categories such as OG 1 | They are shown under "Requirements in the notice" |

The search needs no login and has no robots.txt, but ANAC does not document it as a service. If it changes,
this step fails with a message and the rest of the update goes on.

**Past results and early notices.** Each update also reads who won (ANAC and TED), and market surveys and plans
(ANAC). It takes about two minutes: first the newest days, then further back until a year is saved. Direct awards
below the limit are left out, and private persons who won are not named. TED only names the winners of a tender with
several lots, not who won which lot, so no price is given to one of them. The end of a contract comes from TED, or is
calculated from the day of signing and the duration, and then says so.

A tender without buyer files gets a short summary of its notice, `ted-notice.txt` or `anac-notice.txt`. It is
removed once real files arrive. `collect` visits every buyer once, closest deadline first. `refresh` does all
of this.

### Buyer websites

| Kind of site | How the documents are found | Code |
| --- | --- | --- |
| AFLink portals (PlaceVdA, ACI, GIADA, SoReSa, EmPULIA, S.TEL.LA, SATER) | Their public data feed or the page itself. Every file has a checksum | `portals/aflink.py`, `portals/lazio.py` |
| Sintel and ARIA | Search of the open tenders by CIG, then by title words | `portals/sintel.py` |
| acquistitelematici, also under a buyer's own address | Their public JSON list, by CIG, then by title words | `start_pages.py` |
| Traspare, TuttoGare, portalegare | Their public HTML list | `start_pages.py` |
| EmPULIA | Their public list, by CIG, then by deadline and buyer | `start_pages.py` |
| Any other page | Links that look like tender documents | `crawler.py` |

Many notices link only to the start page of a portal. The CIG then finds the right tender
there, even when the buyer changed the title or the deadline. TED does not give this code, so
ANAC's register supplies it for tenders from TED too (table `tender_codes`). Without a code,
`title_match.py` compares title, buyer and deadline, and takes only a single good match.

The collector reads the robots.txt of every site first. It stays away from closed
pages and keeps the pause a site asks for (`site_rules.py`). It does not get around
logins or bot checks. A site that does not answer twice is left out for half an hour,
and no tender takes longer than 15 minutes.
Some regional sites do not answer from outside Italy, so a computer in Italy may
collect more.

For everything else, the page "Files to add" in the web app gives the reason, the
buyer's page and a place to drop the downloaded files. The command line has
`import-docs --tender-id ID FOLDER` and `import-docs --list`.
