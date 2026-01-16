"""Smoke test for the TED Search API (no key required).

Sends one small expert-search query and saves the raw response to sample.json.
Useful for checking connectivity and seeing the real field shapes before
changing ingest_ted.py.
"""

import json

import requests
from src.tender_ai.core.config import TED_SEARCH_URL

# Minimal query: the five Italian notices, only a few fields.
body = {
    "query": "buyer-country = ITA",
    "fields": ["publication-number", "notice-title", "buyer-name"],
    "page": 1,
    "limit": 5,
}


def main():
    response = requests.post(TED_SEARCH_URL, json=body, timeout=30)
    print("Status:", response.status_code)

    # Keep the raw payload for inspection; this file is not used by the pipeline.
    with open("sample.json", "w", encoding="utf-8") as f:
        json.dump(response.json(), f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
