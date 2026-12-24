"""Shared paths and network defaults.

The database stores project-relative paths. Run commands from the project
root to keep existing file references portable between machines.
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = Path(os.getenv("TENDER_DATA_DIR") or "data").expanduser()
DB_PATH = DATA_DIR / "tenders.db"
RAW_DIR = DATA_DIR / "raw" / "ted"
DOCS_DIR = DATA_DIR / "docs"
EXTRACTIONS_DIR = DATA_DIR / "extractions"
MODELS_DIR = PROJECT_ROOT / DATA_DIR / "models"
OCR_ROOT = Path(os.getenv("TENDER_OCR_ROOT") or PROJECT_ROOT / ".venv/ocr/usr").expanduser()
TED_SEARCH_URL = "https://api.ted.europa.eu/v3/notices/search"
HEADERS = {"User-Agent": "TenderResearchBot/0.1"}
