"""Local MCP entry point for checking a bid deadline against supplied pages."""

import os
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from tender_ai.documents.document_text import Page
from tender_ai.extraction.extract import extract
from tender_ai.watch.ledger import review_queue

server = FastMCP("Tender AI")
PageText = Annotated[str, Field(min_length=1, max_length=8000)]


class Verification(BaseModel):
    status: Literal["supported", "missing", "review"]
    reasons: list[str]


class DeadlineMatch(BaseModel):
    value: str
    page: int
    evidence: str
    citation_checked: bool


class DeadlineResult(BaseModel):
    verification: Verification
    matches: list[DeadlineMatch]


@server.tool()
def check_bid_deadline(
    pages: Annotated[list[PageText], Field(min_length=1, max_length=8)],
) -> DeadlineResult:
    """Check up to eight consecutive plain-text pages for a bid deadline using local rules.
    Citations count from the first supplied page. Evidence strings contain source text.
    A missing match or a review status requires someone to inspect the tender.
    """
    if any(not text.strip() for text in pages):
        raise ValueError("Supply text for every page.")

    def read_pages(_source):
        return [Page(number, text, "text") for number, text in enumerate(pages, start=1)]

    report = extract(["supplied-pages.txt"], page_reader=read_pages)
    return DeadlineResult(
        verification=report["verification"]["deadline"], matches=report["fields"]["deadline"]
    )


class ReviewItem(BaseModel):
    notice: str
    run_id: str
    title: str
    source: str
    lot_dates: object
    outcome: Literal["verify_submission_time", "flag_for_review"]
    reason: str


class OpenReviews(BaseModel):
    items: list[ReviewItem]


@server.tool()
def list_open_reviews(limit: Annotated[int, Field(ge=1, le=100)] = 20) -> OpenReviews:
    """Read the latest open human-review tasks saved by the daily watch, oldest first."""
    return OpenReviews(items=review_queue(Path(os.getenv("TENDER_WATCH_DIR", "data/watch")), limit))


if __name__ == "__main__":
    server.run()
