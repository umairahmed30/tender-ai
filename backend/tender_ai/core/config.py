"""Shared paths and network defaults.

The database stores paths such as data/docs/…, relative to the backend folder.
Run every command from there.
"""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("TENDER_DATA_DIR") or "data").expanduser()
DB_PATH = DATA_DIR / "tenders.db"
RAW_DIR = DATA_DIR / "raw" / "ted"
ANAC_RAW_DIR = DATA_DIR / "raw" / "anac"
DOCS_DIR = DATA_DIR / "docs"
EXTRACTIONS_DIR = DATA_DIR / "extractions"
MODELS_DIR = BACKEND_DIR / DATA_DIR / "models"
OCR_ROOT = Path(os.getenv("TENDER_OCR_ROOT") or BACKEND_DIR / ".venv/ocr/usr").expanduser()
TED_SEARCH_URL = "https://api.ted.europa.eu/v3/notices/search"
ANAC_SITE = "https://pubblicitalegale.anticorruzione.it"
HEADERS = {"User-Agent": "TenderResearchBot/0.1"}
