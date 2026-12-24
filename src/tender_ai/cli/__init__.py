"""Run Tender AI commands from the project root."""

import argparse
import sys
from importlib import import_module

from tender_ai.core.logging import configure_logging

COMMANDS = {
    "ingest": ("ingestion.ingest_ted", "main"),
    "enrich": ("ingestion.ingest_ted", "enrich_main"),
    "download": ("downloader.download_docs", "main"),
    "notices": ("ingestion.notice_details", "main"),
    "import-docs": ("downloader.import_docs", "main"),
    "collect": ("downloader.collect_batch", "cli"),
    "refresh": ("services.refresh_app", "main"),
    "setup-ai": ("ai.setup_ai", "install"),
    "extract": ("extraction.extract", "main"),
    "check-documents": ("reports.check_documents", "main"),
    "check-extraction": ("reports.check_extraction", "main"),
    "check-fields": ("reports.check_fields", "main"),
    "brief": ("reports.brief_tenders", "main"),
    "search": ("rag.search_pages", "main"),
    "ask": ("rag.ask", "main"),
    "index": ("rag.index_tenders", "main"),
    "match": ("matching.cli", "main"),
    "serve": ("api.server", "main"),
    "benchmark": ("evaluation.benchmark", "main"),
    "benchmark-requirements": ("evaluation.requirements", "main"),
    "benchmark-matching": ("evaluation.matching", "main"),
    "benchmark-rag": ("evaluation.retrieval", "main"),
}


def run(command):
    configure_logging()
    module, entry = COMMANDS[command]
    if command in {"ingest", "enrich", "setup-ai"}:
        description = {
            "ingest": "Fetch one recent Italian notice from TED.",
            "enrich": "Backfill CPV codes and place of performance for saved notices.",
            "setup-ai": "Download and verify the local multilingual model.",
        }
        argparse.ArgumentParser(description=description[command]).parse_args()
    return getattr(import_module("tender_ai." + module), entry)()


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Use COMMAND --help for options.")
    parser.add_argument("command", choices=COMMANDS)
    command = parser.parse_args(sys.argv[1:2]).command
    original = sys.argv
    try:
        sys.argv = [f"{original[0]} {command}", *original[2:]]
        return run(command)
    finally:
        sys.argv = original
