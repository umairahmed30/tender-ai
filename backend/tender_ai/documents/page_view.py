"""Show a page of a saved PDF as a picture, and find a quotation on it."""

import re
import subprocess
from difflib import SequenceMatcher
from functools import lru_cache
from html import unescape
from pathlib import Path

# Shorter runs of equal words are chance: "della presente" stands on every page.
SHORTEST_RUN = 4


@lru_cache(maxsize=64)
def _words(path, page, _changed):
    """Read the words of a PDF page with their position, as shares of the page size."""
    try:
        text = subprocess.run(
            ["pdftotext", "-bbox", "-f", str(page), "-l", str(page), path, "-"],
            capture_output=True,
            timeout=30,
            check=True,
        ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return []
    size = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', text)
    if not size:
        return []
    width, height = float(size[1]), float(size[2])
    if not width or not height:
        return []
    return [
        (
            unescape(m[5]),
            [float(m[1]) / width, float(m[2]) / height, float(m[3]) / width, float(m[4]) / height],
        )
        for m in re.finditer(
            r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>', text
        )
    ]


def page_words(path, page):
    """Return the words of a PDF page with their boxes. A scan has none."""
    return _words(str(path), page, Path(path).stat().st_mtime_ns)


def quote_marks(path, page, quote):
    """Return the boxes of a quotation on a page, one for each piece of a line."""
    words = [(re.sub(r"\W+", "", word).lower(), box) for word, box in page_words(path, page)]
    words = [(word, box) for word, box in words if word]
    wanted = [word for word in (re.sub(r"\W+", "", part).lower() for part in quote.split()) if word]
    if not words or not wanted:
        return []
    shortest = min(SHORTEST_RUN, len(wanted))
    # Tables and columns can put the words of one quotation in several places.
    runs = SequenceMatcher(None, wanted, [word for word, _ in words], autojunk=False).get_matching_blocks()
    lines = []
    for run in runs:
        if run.size < shortest:
            continue
        line = None
        for _, (left, top, right, bottom) in words[run.b : run.b + run.size]:
            middle = (top + bottom) / 2
            if line and line[1] < middle < line[3] and left >= line[0]:
                line[2], line[1], line[3] = max(line[2], right), min(line[1], top), max(line[3], bottom)
            else:
                line = [left, top, right, bottom]
                lines.append(line)
    return [dict(box=[round(edge, 4) for edge in line], value=True) for line in lines]


def page_image(path, page):
    """Draw one PDF page as a PNG picture."""
    try:
        done = subprocess.run(
            ["pdftoppm", "-png", "-r", "110", "-f", str(page), "-l", str(page), str(path)],
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"The page could not be drawn: {exc}") from exc
    if not done.stdout.startswith(b"\x89PNG"):
        raise ValueError("This page could not be drawn.")
    return done.stdout
