"""Request and response schemas for the Tender AI HTTP API."""

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TenderSummary(BaseModel):
    """Compact notice data shown in tender lists."""

    tender_id: str
    title: str | None = None
    buyer: str | None = None
    publication_date: str | None = None
    notice_type: str | None = None
    cpv_codes: list[str] = Field(default_factory=list)
    place_of_performance: list[str] = Field(default_factory=list)
    download_status: str | None = None
    deadline: str | None = None
    deadline_at: str | None = Field(default=None, description="Official date and Italian time")
    deadline_changes: int = 0
    estimated_value: float | None = None
    currency: str = "EUR"
    document_count: int = 0
    indexed_pages: int = 0
    indexed_chunks: int = 0


class TenderList(BaseModel):
    """Paginated list of notices."""

    items: list[TenderSummary]
    total: int
    limit: int
    offset: int


class DocumentSummary(BaseModel):
    """A saved buyer document and its cached index coverage."""

    name: str
    type: str
    pages: int = 0
    chunks: int = 0


class DeadlineVersion(BaseModel):
    """The deadline stated in one published version of the notice."""

    deadline: str
    notice: str
    published: str
    reason: str = ""


class Clause(BaseModel):
    """One rule found in the buyer documents, with the page that states it."""

    kind: str
    title: str
    detail: str
    source: str
    page: int
    excerpt: str


class TenderDetail(TenderSummary):
    """One notice with its saved documents and all saved deadlines."""

    deadlines: list[str] = Field(default_factory=list)
    documents: list[DocumentSummary] = Field(default_factory=list)
    history: list[DeadlineVersion] = Field(default_factory=list)
    durations: list[str] = Field(default_factory=list)
    description: str | None = None
    requirements: list[str] = Field(default_factory=list)
    guarantee: list[str] = Field(default_factory=list)
    buyer_pages: list[str] = Field(default_factory=list)
    eligibility: list[Clause] = Field(default_factory=list)
    penalties: list[Clause] = Field(default_factory=list)


class MatchRequest(BaseModel):
    """Company profile and screening options for the matching engine."""

    profile: dict[str, Any]
    today: date | None = None
    tender_id: str | None = Field(default=None, max_length=64)
    include_all: bool = False
    limit: int = Field(default=20, ge=0, le=500, description="Maximum results; 0 returns all.")

    @field_validator("tender_id")
    @classmethod
    def clean_tender_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SignalResult(BaseModel):
    """One explainable matching signal with its evidence."""

    name: str
    status: str
    detail: str
    evidence: list[Any] = Field(default_factory=list)
    weight: int


class MatchResult(BaseModel):
    """Ranked screening decision for a single notice."""

    tender_id: str
    title: str
    buyer: str
    publication_date: str | None = None
    deadline: str | None = None
    score: int
    decision: str
    signals: list[SignalResult]
    reasons: list[str]
    documents: int


class MatchResponse(BaseModel):
    """Matching results and aggregate decision counts."""

    profile: str
    evaluated: int
    shown: int
    summary: dict[str, int]
    results: list[MatchResult]


class QuestionRequest(BaseModel):
    """A document question and retrieval options."""

    question: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=10, ge=1, le=25)
    min_score: float = Field(default=0.25, ge=0.0, le=1.0)
    use_llm: bool = False
    refresh: bool = False

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Enter a question.")
        return cleaned


class Citation(BaseModel):
    """A source page supporting an answer."""

    source: str
    page: int
    label: str
    excerpt: str
    score: float


class Passage(BaseModel):
    """A retrieved passage with its ranking signals."""

    model_config = ConfigDict(extra="allow")

    tender_id: str
    source: str
    page: int
    chunk: int
    text: str
    semantic_score: float
    lexical_score: float
    has_hint: bool
    anchored: bool
    score: float
    label: str


class AskResponse(BaseModel):
    """A cited answer or an explicit refusal."""

    question: str
    answer: str
    mode: str
    low_confidence: bool
    top_score: float | None = None
    citations: list[Citation]
    passages: list[Passage]


class HealthResponse(BaseModel):
    """Service and local data readiness."""

    status: str
    database: str
    tenders: int
    indexed_tenders: int
    ai_available: bool
    version: str
