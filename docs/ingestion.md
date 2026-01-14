# Collect Italian tender notices

Run from the project root with the dependencies in requirements.txt installed.
These commands make network requests and write to the selected data directory.

```bash
.venv/bin/python src/tender.py collect --limit 5
.venv/bin/python src/tender.py check-documents
```

The collector combines queued notices with recent standard Italian TED notices.
It saves raw search results before inserting new publication numbers into SQLite.
The downloader follows buyer links, tries the TED notice for missing links and
records unresolved portals for review. Inspect data/document_coverage.csv and
the attachment inventories under data/docs before assuming a file set is complete.

Use `.venv/bin/python src/tender.py refresh` for retries, a fresh batch and a
coverage update. Add `--daily` to keep the process running. Run extraction
separately for each selected tender.

## Official TED data for every tender

```bash
.venv/bin/python src/tender.py notices --add 200
.venv/bin/python src/tender.py collect --pending-only --limit 100
```

`notices` reads TED's public API. It stores the current deadline and time, value,
duration, requirements and every earlier deadline of the same procedure. A tender
without buyer files gets `ted-notice.txt`, a citable summary of the public notice.
It is removed once real buyer files arrive. `--add` first saves new open tenders,
one per procedure. The second command visits only sites that usually allow
automated collection.

Some sites block automated tools or forbid them in robots.txt. The collector
respects that. Use `import-docs --list` and `import-docs --tender-id ID FOLDER`
for files saved by hand.
