"""Name the reason why a visit to a buyer's website brought no documents."""

import re
from pathlib import Path

from tender_ai.database.notices import is_summary

# Each kind of problem, with the words in the collector's notes that show it. The first match counts.
SIGNS = (
    ("rules", r"asks automated tools not to"),
    ("blocked", r"requires a browser check|human verification required: http|\b40[13] Client Error"),
    ("not_yet", r"has not published this tender page|has not added files to this tender page"),
    (
        "no_answer",
        r"does not answer from this computer|Max retries exceeded|timed out|Connection aborted|"
        r"cannot show its rules|\b429 Client Error|\b50\d Server Error|name resolution|"
        r"No address associated|Name or service not known",
    ),
    ("not_found", r"no confirmed tender|no unique|not? .*match for|identity mismatch"),
)
# Another automatic visit cannot help with these.
BY_HAND = ("rules", "blocked")


def problem(result):
    """Name the problem from the notes of a visit."""
    # The TED website is only a fallback, so its own checks say nothing about the buyer.
    notes = "\n".join(note for note in result.get("details", []) if "Notice fallback" not in note)
    return next((kind for kind, sign in SIGNS if re.search(sign, notes, re.I)), "no_files")


def has_documents(paths):
    """True when a saved path list holds more than the public notice."""
    return any(not is_summary(path) and Path(path).name != "ted_notice.pdf" for path in paths)
