"""Read private settings from the .env file in the backend folder.

The file is ignored by Git. A variable that is already set in the terminal wins.
"""

import os
import re
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def load_settings(file=ENV_FILE):
    """Set the TENDER_ variables of the file. Returns the names that were set."""
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    found = []
    for line in lines:
        match = re.fullmatch(r"\s*(?:export\s+)?(TENDER_[A-Z_]+)\s*=\s*(.*?)\s*", line)
        if not match:
            continue
        name, value = match.groups()
        if value[:1] in "\"'" and value[:1] == value[-1:] and len(value) > 1:
            value = value[1:-1]
        else:
            value = re.sub(r"(?:^|\s+)#.*$", "", value)
        if value and name not in os.environ:
            os.environ[name] = value
            found.append(name)
    return found
