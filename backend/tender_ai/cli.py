"""Choose the command to run. Each one is a module that is only loaded when needed."""

import argparse
import sys
from importlib import import_module

from tender_ai.core.logging import configure_logging
from tender_ai.core.settings import load_settings

# Each command with its module and function. `python tender.py --help` lists them.
COMMANDS = {
    # Every day
    "start": ("services.start", "main"),
    "refresh": ("services.daily_update", "main"),
    "schedule": ("services.schedule", "main"),
    "backup": ("services.backup", "main"),
    # Single steps of the update
    "notices": ("ted.notice_details", "main"),
    "anac": ("anac.notices", "main"),
    "collect": ("collector.batch", "main"),
    "import-docs": ("collector.by_hand", "main"),
    "check-documents": ("services.coverage", "main"),
    "index": ("rag.index_tenders", "main"),
    # Use it without the web app
    "serve": ("api.server", "main"),
    "match": ("matching.cli", "main"),
    "ask": ("rag.ask", "main"),
    "extract": ("extraction.extract", "main"),
    "hybrid": ("hybrid.pipeline", "main"),
    # Setup and quality
    "setup-ai": ("ai.setup_ai", "main"),
    "benchmark-requirements": ("evaluation.requirements", "main"),
    "benchmark-matching": ("evaluation.matching", "main"),
    "benchmark-rag": ("evaluation.retrieval", "main"),
    "benchmark-hybrid": ("evaluation.hybrid", "main"),
}


def run(command):
    load_settings()  # Before the command is imported, because modules read their settings then.
    configure_logging()
    module, function = COMMANDS[command]
    return getattr(import_module("tender_ai." + module), function)()


def main():
    """Find the module behind the command that was typed, and run it."""
    parser = argparse.ArgumentParser(description=__doc__, epilog="Use COMMAND --help for options.")
    parser.add_argument("command", choices=COMMANDS)
    command = parser.parse_args(sys.argv[1:2]).command
    original = sys.argv
    try:
        sys.argv = [f"{original[0]} {command}", *original[2:]]
        return run(command)
    finally:
        sys.argv = original
