"""Request and response schemas for the Tender AI HTTP API."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from tender_ai.matching.requirement_checks import NOTICE

BidStatus = Literal["interested", "preparing", "submitted", "won", "lost"]
TaskStatus = Literal["todo", "doing", "waiting", "done"]


class Fit(BaseModel):
    """How well a tender fits the chosen company."""

    decision: str
    score: int = Field(description="0 to 100")


class Progress(BaseModel):
    """How many different facts and rules a person has checked. Conflicts are the ones not solved yet."""

    total: int
    checked: int
    wrong: int
    conflicts: int


class TenderSummary(BaseModel):
    """Compact notice data shown in tender lists."""

    tender_id: str
    title: str | None = None
    buyer: str | None = None
    publication_date: str | None = None
    notice_type: str | None = None
    cpv_codes: list[str] = Field(default_factory=list)
    kind: str | None = Field(default=None, description="works, services or supplies")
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
    added_at: str | None = Field(default=None, description="When it was saved here, in Italian time")
    bid_status: BidStatus | None = Field(default=None, description="Set for a tender you are following")
    fit: Fit | None = Field(default=None, description="Set when a company is chosen")
    hidden: bool = Field(default=False, description="A person does not want to see it again")


class TenderList(BaseModel):
    """Paginated list of notices."""

    items: list[TenderSummary]
    total: int
    limit: int
    offset: int


class MissingDocuments(BaseModel):
    """An open tender without buyer documents, and why the tool did not get them."""

    tender_id: str
    title: str | None = None
    buyer: str | None = None
    deadline: str | None = None
    kind: str = Field(description="Why the documents are missing, one of the kinds in services/missing.py")
    page: str | None = Field(default=None, description="The buyer's page with the documents")
    bid_status: BidStatus | None = None


class MissingList(BaseModel):
    """Tenders that wait for documents. Your bids come first, then the closest deadline."""

    items: list[MissingDocuments]
    total: int
    counts: dict[str, int] = Field(
        description="Tenders that need a person, and those that the next update tries"
    )


class DocumentSummary(BaseModel):
    """A saved buyer document and its cached index coverage."""

    name: str
    type: str
    pages: int = 0
    chunks: int = 0
    label: str = Field(default="", description="Readable file name")
    added_by_hand: bool = Field(default=False, description="Added by a person, so it can be removed")


class DeadlineVersion(BaseModel):
    """The deadline stated in one published version of the notice."""

    deadline: str
    notice: str
    published: str
    reason: str = ""


class Check(BaseModel):
    """What a person decided about one finding."""

    result: Literal["verified", "wrong", "settled"]
    note: str = ""
    person: str = ""
    at: str
    title: str
    detail: str
    source: str
    page: int


class CheckRequest(BaseModel):
    result: Literal["verified", "wrong", "settled"]
    note: str = Field(default="", description="Required unless the result is verified")


class Clause(BaseModel):
    """One rule found in the buyer documents, with the page that states it."""

    kind: str
    title: str
    detail: str
    source: str
    document: str = Field(default="", description="File name, to open the page")
    page: int
    excerpt: str
    key: str = Field(default="", description="Identifies the finding, to save a check")
    check: Check | None = None


class AwardClause(Clause):
    """How the winner is chosen, as stated on one page."""

    unclear: bool = Field(default=False, description="Other pages say something else, or it is for some lots")


class Citation(BaseModel):
    """The page that states something, with its words."""

    source: str
    document: str
    page: int
    excerpt: str


class Cited(Citation):
    """A value with the page that states it."""

    name: str = ""
    value: str


class Lot(BaseModel):
    """One lot as the documents describe it."""

    lot: int
    cig: str = ""
    amounts: list[Cited]
    deadlines: list[Cited]
    unclear: bool = Field(description="The documents give different values for the same thing")


class NoticeLot(BaseModel):
    """One lot of the official notice."""

    title: str
    cig: str = ""
    value: str | None = None
    deadline: str | None = None


class KeyFact(BaseModel):
    """A fact that the official notice states too, compared with the documents."""

    kind: str
    title: str
    state: Literal["same", "earlier", "different", "documents_only", "missing"] = Field(
        description="earlier: the documents show a deadline that was moved since"
    )
    official: str | None = Field(description="What the official notice says")
    detail: str = Field(description="What the documents say")
    others: list[Cited] = Field(default_factory=list, description="Other values that the documents also give")
    source: str = ""
    document: str = ""
    page: int = 0
    excerpt: str = ""
    key: str = ""
    check: Check | None = None


class Activity(BaseModel):
    """One entry of the history of a tender."""

    at: str
    person: str
    action: str
    detail: str


class PageView(BaseModel):
    """One page of a saved document, with a quotation marked on it."""

    label: str
    image: bool = Field(description="A picture of the page can be shown")
    text: str
    marks: list["Mark"]


class Bid(BaseModel):
    """A tender somebody is working on, with changes they have not confirmed yet."""

    status: BidStatus
    notes: str = ""
    started_at: str
    updated_at: str
    moved_from: str | None = Field(default=None, description="The deadline seen last, when it moved")
    new_documents: bool = False


class TaskSummary(BaseModel):
    """How far the checklist of a bid is."""

    total: int
    done: int
    next_due: str | None = None


class Suggestion(BaseModel):
    """Something that could go on the checklist. ``key`` names the finding or the usual step."""

    key: str = Field(default="", max_length=100)
    title: str = Field(max_length=300)
    detail: str = Field(default="", max_length=1000)


class Task(Suggestion):
    """One line of the checklist of a bid."""

    id: int
    person: str = ""
    due: str | None = None
    done_at: str | None = None
    done_by: str = ""
    status: TaskStatus = "todo"
    notes: str = ""


class OpenTask(Task):
    """An open task with the tender it belongs to."""

    tender_id: str
    tender_title: str
    buyer: str
    deadline: str | None = None
    alert: Literal["late", "soon", "after_deadline"] | None = Field(
        description="late: the date has passed. soon: due within 3 days. after_deadline: planned too late"
    )


class NewTask(Suggestion):
    person: str = Field(default="", max_length=200)
    due: date | None = None

    @field_serializer("due")
    def day(self, due: date | None) -> str | None:
        return due and due.isoformat()


class TasksRequest(BaseModel):
    tasks: list[NewTask] = Field(min_length=1, max_length=50)


class TaskChange(BaseModel):
    """What to change. Missing fields keep their value, and an empty date removes it."""

    title: str | None = Field(default=None, max_length=300)
    person: str | None = Field(default=None, max_length=200)
    due: date | None = None
    done: bool | None = None
    status: TaskStatus | None = None
    notes: str | None = Field(default=None, max_length=5000)

    @field_serializer("due")
    def day(self, due: date | None) -> str | None:
        return due and due.isoformat()


class BidItem(TenderSummary):
    """A tracked tender for the list of bids."""

    bid: Bid
    tasks: TaskSummary | None = None
    progress: Progress


class BidRequest(BaseModel):
    """What to change. Missing fields keep their value."""

    status: BidStatus | None = None
    notes: str | None = None


class LabelLink(BaseModel):
    """The address of one label."""

    set: str
    tender_id: str
    field: str


class LabelSet(BaseModel):
    """How far a set of labels is checked. ``next`` is the first unchecked one."""

    name: str
    tenders: int
    total: int
    correct: int
    corrected: int
    unsure: int
    next: LabelLink | None = None
    unclear: list[LabelLink] = Field(description="Quotes that an Italian speaker should read")


class LabelPlace(BaseModel):
    """A page to look at for one label."""

    name: str
    label: str
    page: int
    named: bool = Field(description="The page that the draft names")
    image: bool = Field(description="The page can be shown as a picture")
    excerpt: str
    text: str


class LabelQuestion(LabelLink):
    """One draft label with the pages that should prove it. ``value`` is null for "not mentioned"."""

    title: str
    buyer: str
    value: str | None = None
    page: int | None = None
    quote: str | None = None
    quote_en: str | None = Field(default=None, description="English translation of the quote")
    unclear: str | None = Field(default=None, description="Why an Italian speaker should read the quote")
    notes: str | None = None
    check: dict[str, Any] | None = None
    number: int
    total: int
    checked: int
    places: list[LabelPlace]
    previous: LabelLink | None = None
    next: LabelLink | None = None


class LabelAnswer(BaseModel):
    """What a person found. With "corrected", no value means that the documents say nothing."""

    result: Literal["correct", "corrected", "unsure"]
    value: str | None = Field(default=None, max_length=100)
    page: int | None = None


class Mark(BaseModel):
    """A word on a page: left, top, right and bottom as shares of the page size."""

    box: list[float]
    value: bool = Field(description="It is the value itself, not only a related word")


class Unread(BaseModel):
    """Numbers for the menu."""

    companies: int
    bids: int
    reminders: int = Field(default=0, description="Deadlines of bids that are near")
    late_tasks: int = Field(default=0, description="Tasks of running bids whose date has passed")
    running: bool = Field(default=False, description="An update is running")


class CheckValue(BaseModel):
    """A value inside the text of a check, so that each language can write it its own way."""

    kind: Literal["money", "date", "text"]
    value: str


class RequirementCheck(BaseModel):
    """One rule of the buyer compared with the company data. Never says that a company may bid."""

    kind: str
    title: str
    asks: str
    optional: bool = Field(description="The rule only earns points")
    status: Literal["pass", "fail", "review", "unknown"]
    text: str = Field(description="The reason, with {0} and {1} for the values")
    values: list[CheckValue]
    detail: str = Field(description="The reason with its values filled in")
    records: list[dict[str, Any]] = Field(description="The company records it was compared with")
    source: str
    document: str
    page: int
    excerpt: str
    key: str = Field(default="", description="The key of the rule on the tender page")


class TenderDetail(TenderSummary):
    """One notice with its saved documents and all saved deadlines."""

    bid: Bid | None = None
    tasks: list[Task] = Field(default_factory=list, description="The checklist, when you follow the tender")
    suggested_tasks: list[Suggestion] = Field(default_factory=list)
    fit_signals: list[dict[str, Any]] = Field(default_factory=list, description="Why it fits, or not")
    checks: list[RequirementCheck] = Field(
        default_factory=list, description="Each rule compared with the company, for a person to verify"
    )
    checks_notice: str = NOTICE
    deadlines: list[str] = Field(default_factory=list)
    documents: list[DocumentSummary] = Field(default_factory=list)
    history: list[DeadlineVersion] = Field(default_factory=list)
    durations: list[str] = Field(default_factory=list)
    description: str | None = None
    requirements: list[str] = Field(default_factory=list)
    guarantee: list[str] = Field(default_factory=list)
    buyer_pages: list[str] = Field(default_factory=list)
    cig: list[str] = Field(default_factory=list, description="Italian code of each lot, as far as known")
    notice_url: str | None = Field(default=None, description="The official notice on TED or ANAC")
    missing: str | None = Field(default=None, description="Why there are no buyer documents yet")
    eligibility: list[Clause] = Field(default_factory=list)
    penalties: list[Clause] = Field(default_factory=list)
    award: list[AwardClause] = Field(default_factory=list, description="How the winner is chosen")
    lots: list[Lot] = Field(default_factory=list, description="Lots found in the documents")
    notice_lots: list[NoticeLot] = Field(default_factory=list, description="Lots in the official notice")
    facts: list[KeyFact] = Field(default_factory=list)
    progress: Progress
    outdated: list[Check] = Field(description="Checks of findings that newer documents no longer contain")
    activity: list[Activity] = Field(description="Who did what, newest first")
    reading: bool = Field(default=False, description="Documents are being read right now")
    unread_documents: int = 0
    reading_problems: list[str] = Field(default_factory=list)


class UploadResponse(BaseModel):
    """Files saved from one upload, and what was left out."""

    saved: list[str]
    notes: list[str] = Field(default_factory=list)


class MovedDeadline(BaseModel):
    """An open tender whose deadline was officially changed."""

    tender_id: str
    title: str | None = None
    buyer: str | None = None
    before: str
    after: str
    published: str


class RefreshRun(BaseModel):
    """What one daily update did."""

    started_at: str
    finished_at: str
    added: int = 0
    moved: int = 0
    documents: int = 0
    problems: list[str] = Field(default_factory=list)


class RefreshProgress(BaseModel):
    """The step a running update is at. The totals are only known for some steps."""

    name: str
    number: int
    steps: int
    done: int | None = None
    total: int | None = None


class ClosingDay(BaseModel):
    """How many open tenders close on one day."""

    day: str
    total: int = 0
    works: int = 0
    services: int = 0
    supplies: int = 0


class Today(BaseModel):
    """The numbers on the home page."""

    open: int
    added: int = Field(description="Open tenders saved here today or yesterday")
    week: int = Field(description="Open tenders that close within 7 days")
    tasks: int = Field(description="Open tasks of your bids that are late or due within 7 days")
    days: list[ClosingDay] = Field(description="Today and the 13 days after it")


class Updates(BaseModel):
    """Recent changes, for the What's new page."""

    since: str
    running: bool
    progress: RefreshProgress | None = None
    stopped: RefreshProgress | None = Field(default=None, description="Where the newest update was cut off")
    last_run: RefreshRun | None = None
    added: int
    moved: list[MovedDeadline] = Field(default_factory=list)


class Search(BaseModel):
    """A kept search. ``query`` is the part of the address after the question mark."""

    id: int
    name: str
    query: str


class SearchRequest(BaseModel):
    name: str = Field(max_length=200)
    query: str = Field(max_length=2000)


class Reminder(BaseModel):
    """A bid whose deadline is near."""

    tender_id: str
    title: str | None = None
    buyer: str | None = None
    deadline: str
    days: int
    stage: int
    tasks: TaskSummary | None = None


class CompanyRequest(BaseModel):
    """The profile of a company to save."""

    profile: dict[str, Any]


class Company(BaseModel):
    """A saved company. ``unread`` counts the tenders with changes not marked as read."""

    id: int
    name: str
    profile: dict[str, Any]
    unread: int = 0


class Change(BaseModel):
    """One thing an update found. ``before`` and ``after`` are set for a moved deadline."""

    kind: Literal["new", "deadline", "documents"]
    before: str | None = None
    after: str | None = None
    found_at: str


class Alert(BaseModel):
    """A tender that fits a company, with what is new about it."""

    tender_id: str
    title: str | None = None
    buyer: str | None = None
    deadline: str | None = None
    estimated_value: float | None = None
    currency: str | None = None
    document_count: int = 0
    decision: Literal["shortlist", "review"]
    bid_status: BidStatus | None = None
    seen: bool
    changes: list[Change]


class CompanyAlerts(BaseModel):
    """What is new for one company."""

    id: int
    name: str
    alerts: list[Alert]


class SeenRequest(BaseModel):
    """Mark everything found up to this moment as read."""

    until: str = Field(pattern=r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


Decision = Literal["shortlist", "review", "reject", "outside_region", "ineligible", "expired"]


class MatchRequest(BaseModel):
    """Company profile and screening options for the matching engine."""

    profile: dict[str, Any]
    today: date | None = None
    tender_id: str | None = Field(default=None, max_length=64)
    include_all: bool = False
    decisions: list[Decision] | None = Field(
        default=None, description="Return only these decisions; overrides include_all."
    )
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


class BidNeed(BaseModel):
    """One thing that the bid needs, with where the buyer asks for it."""

    group: Literal["deadline", "documents", "requirements", "award"]
    title: str
    asks: str = Field(description="What the documents say about it")
    status: Literal["satisfied", "missing", "review"] = Field(
        description="satisfied: our data or a person says so. It never means that the bid may be sent"
    )
    text: str = Field(description="The reason, with {0} and {1} for the values")
    values: list[CheckValue]
    detail: str
    source: Citation | None = None
    notice_url: str | None = Field(default=None, description="The official notice, when it says this")
    key: str = Field(default="", description="The key of the rule on the tender page")
    records: list[dict[str, Any]] = Field(description="Company records that it was compared with")
    task: dict[str, Any] | None = Field(
        default=None, description="The task of the checklist that ticks it off"
    )


class BidProblem(BaseModel):
    """Something that does not fit together, or that nobody has checked."""

    text: str
    values: list[CheckValue]
    detail: str
    source: Citation | None = None
    notice_url: str | None = None
    key: str = ""
    section: str = ""


class BidCheck(BaseModel):
    """What a bid still needs. A person has to verify all of it."""

    warning: str
    items: list[BidNeed]
    counts: dict[str, int]
    problems: list[BidProblem]


class MatchResult(BaseModel):
    """Ranked screening decision for a single notice."""

    tender_id: str
    title: str
    buyer: str
    kind: str | None = None
    publication_date: str | None = None
    deadline: str | None = None
    deadline_at: str | None = None
    estimated_value: float | None = None
    currency: str | None = None
    added_at: str | None = None
    bid_status: BidStatus | None = None
    score: int
    decision: str
    signals: list[SignalResult]
    reasons: list[str]
    rule_counts: dict[str, int] = Field(
        default_factory=dict, description="Rules by result: pass, fail, review and unknown"
    )
    checks: list[RequirementCheck] = Field(
        default_factory=list, description="Each rule with its sources. Filled in when one tender is asked for"
    )
    notice: str = NOTICE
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


class WinnerMember(BaseModel):
    """One company of a winning offer. Private persons are not named here, only on the notice."""

    name: str
    code: str
    person: bool = False


class WinningOffer(BaseModel):
    amount: float | None = Field(description="None when the notice does not say who won which lot")
    members: list[WinnerMember]


class Award(BaseModel):
    """One result, with the public notice it comes from."""

    source: Literal["anac", "ted"]
    notice: str
    published: str
    title: str
    cig: str = ""
    buyer: str
    cpv: str = ""
    region: str | None = None
    estimated: float | None = None
    price: float | None = None
    discount: float | None = Field(
        default=None, description="Percent below the estimate, which can include options"
    )
    framework: bool = Field(description="A framework agreement: the price is a ceiling")
    offers: int | None = None
    winners: list[WinningOffer]
    ends: str | None = None
    ends_from: Literal["", "stated", "calculated"] = Field(
        default="", description="calculated: from the day of signing and the duration, without extensions"
    )
    url: str


class DaysCovered(BaseModel):
    since: str
    until: str


class MarketNumbers(BaseModel):
    awards: int
    value: float
    without_price: int
    discount: float | None = Field(description="Median, from at least three awards that can be compared")
    discounts: int


class Winner(BaseModel):
    key: str
    name: str
    wins: int
    alone: int = Field(description="Wins outside a group")
    value: float = Field(description="Prices of the wins outside a group, as far as known")
    buyers: int
    last: str


class MarketBuyer(BaseModel):
    key: str
    name: str
    awards: int
    value: float
    last: str


class MarketOverview(BaseModel):
    """Counted from the saved notices only, never the whole market."""

    covered: dict[str, DaysCovered]
    numbers: MarketNumbers
    winners: list[Winner]
    buyers: list[MarketBuyer]
    awards: list[Award]


class AwardHistory(MarketOverview):
    years: dict[str, float] = Field(description="Value of the awards by year of publication")


class EarlyNotice(BaseModel):
    """A market survey or a plan, before the call for tenders."""

    notice: str
    kind: Literal["survey", "plan"]
    published: str
    deadline: str | None
    title: str
    buyer: str
    cpv: str
    region: str | None
    value: float | None
    documents: str
    url: str
