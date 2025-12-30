# Tender extraction demo

Run these commands from the project folder. The extractor uses saved documents and works offline.

## Show the first tender

```bash
.venv/bin/python src/extract.py --tender-id 857524-2026
```

The local sample has 11 documents and 215 pages. Open [the JSON report](../data/extractions/857524-2026.json) for the exact passages and full page text. The terminal shows a selection.

| Item | What to check | Source |
| --- | --- | --- |
| Bid deadline | 11 January 2027 at noon agrees with the saved TED date. The clarification date is earlier. | [Instructions](../data/docs/857524-2026/disciplinare-di-gara-rev.01.pdf), page 18 |
| Conflicting deadline | 11 December 2027 at noon. Confirm the current deadline with the buyer before relying on either date. | [Announcement](../data/docs/857524-2026/attachments/306e255206291d49/bando-rev.01.pdf), page 4 |
| Estimated value | €695,250.01 | Instructions, page 7 |
| CPV procurement category | 79620000-6 | Instructions, page 7 |
| Eligibility examples | Business registration and turnover requirements | Instructions, page 13 |
| Delay penalties | The clause includes €100 and €200 daily rates for different periods. Check the full conditions. | [Technical specifications](../data/docs/857524-2026/capitolato-tecnico-rev.01.pdf), page 9 |

## Try another tender or a new file

```bash
.venv/bin/python src/extract.py data/docs/861354-2026/*.pdf --output data/extractions/second.json
```

The second example has an overall estimate of €5,660,755.02 and a base amount of €2,604,102.18. Compare pages 10 and 21 of the [instructions](../data/docs/861354-2026/buyer-9b806052675cae23.pdf) for the estimate and the submission deadline of 25 January 2027 at noon.

Replace the file arguments with your own PDF, image or Word file. Group only documents from one tender in a run. Use a different JSON filename to keep previous results. File mode does not check TED.

## Check difficult scans

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The scan test makes temporary JPEG copies of three instruction pages. It checks a sideways page, a tilted page, a compressed page and a heavily blurred copy. It skips if the source PDF is absent.

## How to read the results

The program reads embedded text first. For images and PDF pages with little usable text, OCR reads printed words from the picture. Local Italian and English rules look for dates, euro amounts, CPV codes and relevant passages. Numeric dates use day/month/year or ISO order. Office page numbers refer to the converted PDF.

Review OCR values against the image. OCR confidence measures overall word recognition on a page. A single wrong digit can still change an amount. A missing match means the rules found no evidence. The document may still contain the answer. Eligibility and penalty passages are excerpts. Mixed scanned and selectable text, handwriting, unusual layouts, other languages and very poor images can cause omissions.

## Setup on another Ubuntu machine

Use a Python virtual environment with the packages in requirements.txt. Install the following system tools for the formats you plan to read.

```bash
sudo apt install poppler-utils tesseract-ocr tesseract-ocr-ita tesseract-ocr-eng tesseract-ocr-osd libreoffice openssl
.venv/bin/python -m pip install -r requirements.txt
```

The saved database, source documents and generated reports are local and excluded from Git. Keep the reports private because they contain full document text.

## Local AI demo

The CLI runs a multilingual MiniLM sentence encoder locally. It compares short passages with examples of submission dates, costs, participation requirements and penalties. Numbers come from the source. The model searches for additional deadlines and helps when the rules miss a value or clause. CPV still uses the code pattern. Every AI suggestion needs human review. A similarity score measures resemblance to an example and is not a probability of correctness.

Compare these commands on the same real PDF.

```bash
.venv/bin/python src/extract.py data/docs/861942-2026/buyer-a9127b0739c4ee9f.pdf --no-ai --output data/extractions/rules-deadline.json
.venv/bin/python src/extract.py data/docs/861942-2026/buyer-a9127b0739c4ee9f.pdf --output data/extractions/ai-deadline.json
```

The deadline spans three lines on [page 5 of the announcement](../data/docs/861942-2026/buyer-a9127b0739c4ee9f.pdf). Check the AI suggestion of 29 January 2027 at 18:00 against section IV.3.3.

For a penalty example, run the following command.

```bash
.venv/bin/python src/extract.py data/docs/861358-2026/*.pdf --output data/extractions/italian-demo.json
```

Check [page 49 of attachment 3](../data/docs/861358-2026/1668_Allegato_3.pdf). Section 26 specifies 2% for delays up to seven days and 10% starting on day eight. The two PDFs alone do not establish the deadline.

For a short fictional English example, run `.venv/bin/python src/extract.py examples/ai_demo.txt`.

### Repeat the date comparison

Run `.venv/bin/python src/check_extraction.py`. The [comparison report](../data/extractions/date_check.json) checks sets of dates against saved TED dates. It excludes times, scans without selectable text and non-PDF documents. Only tenders with saved TED dates and at least one PDF are included. Missing means no submission date was extracted. Review means the sets differ. TED and buyer documents can disagree. This development sample was used to tune matching and does not measure accuracy on new tenders.

### Install AI on a new machine

After the base setup, run the following commands once with internet access.

```bash
.venv/bin/python -m pip install -r requirements-ai.txt
.venv/bin/python src/setup_ai.py
```

The setup verifies the model and tokenizer checksums and stores about 128 MB in data/models. Extraction sends no documents to a remote model. If the files or runtime are unavailable, the CLI warns and keeps the rule results. Use `--no-ai` to disable the model explicitly.

## Investigate missing deadlines

Run the following command to compare saved TED dates with PDF text and recheck unresolved tenders using all saved files, including Office, XML and scanned pages.

```bash
.venv/bin/python src/check_extraction.py --inspect-missing
```

This uses local files. The [full audit](../data/extractions/deadline_audit.json) keeps the original text-only comparison in `rules` and `combined`. The `inspection` section records how many files and pages were checked in the second pass, including failures and pages that need review. The second pass runs only on missing dates.

For one example with a separate buyer notice, run the command below.

```bash
.venv/bin/python src/extract.py --tender-id 858040-2026
```

Look at `deadline_summary` in the generated JSON. A date from TED alone never counts as a date extracted from the buyer's document.

| Status | Meaning |
| --- | --- |
| same_date | The extracted date agrees with TED. TED date comparison does not verify the hour. |
| document_only | A document contains a date and there is no saved TED date to compare. |
| ted_only | The only available date comes from the saved notice. Confirm the exact time and any changes with the buyer. |
| review | Sources or times differ, or several possible deadlines need checking by lot. |
| missing | Neither source supplied a usable date. |

The review flag also marks missing times, OCR and AI suggestions. When the instructions explicitly leave a blank, mention the buyer portal or direct readers to another notice, the report includes the file, page and relevant passage. The extractor also checks for a large scanned image beneath a short selectable PDF header. Such pages can have method `text+ocr`.

## Review values, eligibility and penalties

Run `.venv/bin/python src/check_fields.py` after the deadline audit to use the same tender IDs. The [review report](../data/extractions/field_review.md) shows one example per field and links to the source files. [Detailed results](../data/extractions/field_audit.json) include all candidate passages, their page numbers, warnings and the extraction method.

Each reported excerpt must occur on the cited page after whitespace normalization. The script fails if the source check fails. This checks traceability. It cannot prove that a passage applies to your lot or that every requirement has been found. An XML questionnaire may ask about registration without specifying the actual conditions of participation. Check the bidding instructions before relying on it.

The command saves local page text under data/extractions/audit_pages. It reuses unchanged files and runs the extraction rules and local AI again. Add `--refresh` to rebuild page text after changing OCR or document conversion. ZIP archives are recorded as unread files. Only separately listed documents are processed.

## Read the confidence checks

The command `.venv/bin/python src/check_fields.py` also builds the [evidence check for all five fields](../data/extractions/verification.md). For one tender, run `.venv/bin/python src/extract.py --tender-id 857524-2026`. Look for the five status lines or open the JSON report and read `verification`.

- **Supported** means the extractor traced the value to the cited page text and found no issue under the current rules.
- **Needs review** gives the reason for a manual check. Examples include conflicting dates, a TED date without a buyer cutoff, AI suggestions, OCR, multiple CPV codes and competing prices. Eligibility and penalties always need a person to check the scope and conditions.
- **Missing** means the extractor found no usable match in the files it could read. Check for unread files before assuming the information is absent.

Each extracted match has a `citation_checked` flag. It tests the passage and value against the saved page text, allowing normalized dates and CPV spacing. A successful check does not guarantee correct OCR, correct interpretation, or that no later amendment exists. These categories are evidence checks, not probabilities.

## Blurry scan demo

Open [the local image-only PDF](../data/ocr-demo/blurred-scan.pdf) and run the following command from the project folder.

```bash
.venv/bin/python src/extract.py data/ocr-demo/blurred-scan.pdf
```

The demo uses blurred, shaded copies of pages 10 and 21 of the [original instructions](../data/docs/861354-2026/buyer-9b806052675cae23.pdf). Check page 1 for the €5,660,755.02 overall estimate and €2,604,102.18 base price. Check page 2 for 25 January 2027 at noon. The program flags OCR results for review. Run `.venv/bin/python src/extract.py data/ocr-demo/shadowed-deadline.jpg` for a separate image example.

The development check used six JPEG variants of pages 7, 13 and 18 from tender 857524-2026. Each variant had four expected results. We checked the CPV code, estimated value, turnover requirement including its amount, and submission date including time.

| Image condition | Previous matches | Updated matches |
| --- | ---: | ---: |
| Mild blur | 4/4 | 4/4 |
| Moderate blur | 3/4 | 4/4 |
| Strong blur | 1/4 | 3/4 |
| Uneven lighting | 3/4 | 4/4 |
| Dark | 4/4 | 4/4 |
| Low resolution | 4/4 | 4/4 |

The remaining miss was a CPV code whose separator disappeared. These are targeted development checks on repeated pages. They do not estimate accuracy on unseen documents. Always compare important dates and amounts with the original.

## Generate a bidding checklist

From the project folder, run this command for the saved meeting example.

```bash
.venv/bin/python src/extract.py --tender-id 857524-2026 --output data/extractions/meeting-857524.json
```

Open [the checklist](../data/extractions/meeting-857524.checklist.md) in VS Code and press **Ctrl+Shift+V** for a preview. Use the text editor to mark a task with `[x]`. The extractor asks for another output name if it finds checked tasks in that checklist. Save other manual edits in your own copy because an unchecked draft can be regenerated.

You can also pass one or more local files for a single tender. The program creates a Markdown draft next to the JSON report. The JSON `checklist` contains the matched passages grouped by topic. The draft groups repeated matches and includes source links.

For the meeting example, compare the guarantee on page 16, site visit on page 17, upload instructions on page 18, administrative documents on page 20 and points on page 27 of the [instructions](../data/docs/857524-2026/disciplinare-di-gara-rev.01.pdf). The announcement and instructions give different submission dates. The instructions and specifications also show different durations. Confirm these with the buyer.

The checklist uses Italian and English phrase rules after text extraction. A checkbox may represent a verification task, a condition that applies to certain bidders, or a required submission. OCR passages, XML forms and uncertain statements need review. Check the original clauses, amendments and relevant lot for additional requirements.
