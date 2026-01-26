// Shapes returned by the Python API (backend/tender_ai/api/models.py).

export type BidStatus = "interested" | "preparing" | "submitted" | "won" | "lost";

/** Only given when the list is compared with a company. */
export interface Fit {
  decision: string;
  score: number;
}

export type Kind = "works" | "services" | "supplies";

export interface TenderSummary {
  tender_id: string;
  title: string | null;
  buyer: string | null;
  publication_date: string | null;
  cpv_codes: string[];
  kind: Kind | null;
  place_of_performance: string[];
  deadline: string | null;
  deadline_at: string | null;
  deadline_changes: number;
  estimated_value: number | null;
  currency: string | null;
  document_count: number;
  indexed_pages: number;
  added_at: string | null;
  bid_status: BidStatus | null;
  fit?: Fit | null;
  hidden: boolean;
}

/** Changes stay in moved_from and new_documents until the person confirms them. */
export interface Bid {
  status: BidStatus;
  notes: string;
  started_at: string;
  updated_at: string;
  moved_from: string | null;
  new_documents: boolean;
}

/** Something that could go on the checklist. The key names a finding or a usual step. */
export interface Suggestion {
  key: string;
  title: string;
  detail: string;
}

export interface Task extends Suggestion {
  id: number;
  person: string;
  due: string | null;
  done_at: string | null;
  done_by: string;
  status: TaskStatus;
  notes: string;
}

export type TaskStatus = "todo" | "doing" | "waiting" | "done";

/** An open task with the tender it belongs to. */
export interface OpenTask extends Task {
  tender_id: string;
  tender_title: string;
  buyer: string;
  deadline: string | null;
  alert: "late" | "soon" | "after_deadline" | null;
}

export interface BidItem extends TenderSummary {
  bid: Bid;
  tasks: { total: number; done: number; next_due: string | null } | null;
  progress: Progress;
}

export interface TenderList {
  items: TenderSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface Clause {
  kind: string;
  title: string;
  detail: string;
  source: string;
  document: string;
  page: number;
  excerpt: string;
  key: string;
  check: Check | null;
}

export interface Check {
  result: "verified" | "wrong" | "settled";
  note: string;
  person: string;
  at: string;
  title: string;
  detail: string;
  source: string;
  page: number;
}

export type FactState = "same" | "earlier" | "different" | "documents_only" | "missing";

/** A fact of the official notice, compared with the documents. */
/** A value with the page that states it. */
export interface Cited {
  name: string;
  value: string;
  source: string;
  document: string;
  page: number;
  excerpt: string;
}

export interface KeyFact extends Clause {
  state: FactState;
  official: string | null;
  /** Other values that the documents also give. */
  others?: Cited[];
}

/** How the winner is chosen, as stated on one page. */
export interface AwardClause extends Clause {
  /** Other pages say something else, or it is for some lots only. */
  unclear: boolean;
}

export interface Lot {
  lot: number;
  cig: string;
  amounts: Cited[];
  deadlines: Cited[];
  unclear: boolean;
}

export interface NoticeLot {
  title: string;
  cig: string;
  value: string | null;
  deadline: string | null;
}

export interface Progress {
  total: number;
  checked: number;
  wrong: number;
  conflicts: number;
}

export interface Activity {
  at: string;
  person: string;
  action: string;
  detail: string;
}

/** A place in a saved document, with the words to mark there. */
export interface Place {
  document: string;
  page: number;
  quote: string;
}

export interface PageView {
  label: string;
  image: boolean;
  text: string;
  marks: Mark[];
}

export interface TenderDocument {
  name: string;
  label: string;
  type: string;
  pages: number;
  added_by_hand: boolean;
}

export interface UploadResult {
  saved: string[];
  notes: string[];
}

interface UpdateStep {
  name: string;
  number: number;
  steps: number;
  done: number | null;
  total: number | null;
}

export interface Updates {
  since: string;
  running: boolean;
  progress: UpdateStep | null;
  /** Where the newest update was cut off. */
  stopped: UpdateStep | null;
  added: number;
  last_run: {
    started_at: string;
    finished_at: string;
    added: number;
    moved: number;
    documents: number;
    problems: string[];
  } | null;
  moved: {
    tender_id: string;
    title: string | null;
    buyer: string | null;
    before: string;
    after: string;
    published: string;
  }[];
}

export interface Company {
  id: number;
  name: string;
  profile: Profile;
  unread: number;
}

export interface Change {
  kind: "new" | "deadline" | "documents";
  before: string | null;
  after: string | null;
  found_at: string;
}

export interface Alert {
  tender_id: string;
  title: string | null;
  buyer: string | null;
  deadline: string | null;
  estimated_value: number | null;
  currency: string | null;
  document_count: number;
  decision: "shortlist" | "review";
  bid_status: BidStatus | null;
  seen: boolean;
  changes: Change[];
}

export interface CompanyAlerts {
  id: number;
  name: string;
  alerts: Alert[];
}

export interface TenderDetail extends TenderSummary {
  /** Why it fits the first saved company, or not. */
  fit_signals: Signal[];
  checks: RequirementCheck[];
  checks_notice: string;
  tasks: Task[];
  suggested_tasks: Suggestion[];
  bid: Bid | null;
  deadlines: string[];
  documents: TenderDocument[];
  reading: boolean;
  unread_documents: number;
  reading_problems: string[];
  history: { deadline: string; notice: string; published: string; reason: string }[];
  durations: string[];
  description: string | null;
  requirements: string[];
  guarantee: string[];
  buyer_pages: string[];
  cig: string[];
  notice_url: string | null;
  /** Why there are no buyer documents yet. */
  missing: MissingKind | null;
  eligibility: Clause[];
  penalties: Clause[];
  facts: KeyFact[];
  award: AwardClause[];
  lots: Lot[];
  notice_lots: NoticeLot[];
  progress: Progress;
  outdated: Check[];
  activity: Activity[];
}

export interface Health {
  tenders: number;
  indexed_tenders: number;
  ai_available: boolean;
}

export interface Answer {
  answer: string;
  mode: string;
  low_confidence: boolean;
  citations: { source: string; page: number; label: string; excerpt: string }[];
}

export type Status = "pass" | "fail" | "review" | "unknown" | "not_applicable";
export type Decision = "shortlist" | "review" | "outside_region" | "ineligible" | "expired";

/** A record of the company that a rule was compared with. */
export interface CompanyRecord {
  type: "certificate" | "contract" | "turnover";
  name: string;
  from?: string;
  until?: string;
  amount?: string;
  file: string;
  details: string[];
  role?: string;
}

/** One rule of the buyer compared with the company data. */
export interface RequirementCheck {
  kind: string;
  title: string;
  asks: string;
  optional: boolean;
  status: "pass" | "fail" | "review" | "unknown";
  text: string;
  values: { kind: "money" | "date" | "text"; value: string }[];
  detail: string;
  records: CompanyRecord[];
  source: string;
  document: string;
  page: number;
  excerpt: string;
  key: string;
}

export type NeedStatus = "satisfied" | "missing" | "review";

type Reasoned = Pick<RequirementCheck, "text" | "values" | "detail">;
type Citation = Pick<Cited, "source" | "document" | "page" | "excerpt">;

/** One thing that the bid needs, with where the buyer asks for it. */
export interface BidNeed extends Reasoned {
  group: "deadline" | "documents" | "requirements" | "award";
  title: string;
  asks: string;
  status: NeedStatus;
  source: Citation | null;
  notice_url: string | null;
  key: string;
  records: CompanyRecord[];
  task: { key: string; id: number | null; done: boolean } | null;
}

/** Something that does not fit together, or that nobody has checked. */
export interface BidProblem extends Reasoned {
  source: Citation | null;
  notice_url: string | null;
  key: string;
  section: string;
}

export interface BidCheck {
  warning: string;
  items: BidNeed[];
  counts: Record<NeedStatus, number>;
  problems: BidProblem[];
}

interface Signal {
  name: string;
  status: Status;
  detail: string;
  evidence: unknown[];
  weight: number;
}

export interface Match {
  tender_id: string;
  kind: Kind | null;
  title: string;
  buyer: string;
  deadline: string | null;
  deadline_at: string | null;
  estimated_value: number | null;
  currency: string | null;
  added_at: string | null;
  bid_status: BidStatus | null;
  score: number;
  decision: Decision;
  signals: Signal[];
  documents: number;
  rule_counts?: Record<RequirementCheck["status"], number>;
}

export interface MatchResponse {
  profile: string;
  evaluated: number;
  summary: Partial<Record<Decision | "reject", number>>;
  results: Match[];
}

export interface ClosingDay extends Record<Kind, number> {
  day: string;
  total: number;
}

/** The numbers on the home page. */
export interface Today {
  open: number;
  added: number;
  week: number;
  tasks: number;
  days: ClosingDay[];
}

export interface Catalogue {
  services: { name: string; cpv: string[]; phrases: string[] }[];
  regions: string[];
  certificates: { name: string; about: string }[];
}

export interface PastContract {
  title: string;
  /** The year it ended. */
  ended: number;
  amount_eur: number;
  buyer?: string;
  start?: string;
  end?: string;
  services?: string[];
  cpv?: string[];
  role?: string;
  file?: string;
}

export interface SavedSearch {
  id: number;
  name: string;
  query: string;
}

/** A bid that is still to be sent, 7, 3 or 1 days before its deadline. */
export interface Reminder {
  tender_id: string;
  title: string | null;
  buyer: string | null;
  deadline: string;
  days: number;
  stage: number;
  tasks: BidItem["tasks"];
}

export interface CertificateDetails {
  issuer?: string;
  number?: string;
  /** The work it covers. */
  scope?: string;
  issued?: string;
  /** The name of the file, on the company's own computer. */
  file?: string;
}

export interface Profile {
  name: string;
  services: Record<string, string[]>;
  cpv_prefixes?: string[];
  regions?: string[];
  certifications?: string[];
  certificate_expiry?: Record<string, string>;
  certificate_details?: Record<string, CertificateDetails>;
  past_contracts?: PastContract[];
  annual_turnover_eur_ex_vat?: Record<string, number>;
}

export interface LabelLink {
  set: string;
  tender_id: string;
  field: string;
}

export interface LabelSet {
  name: string;
  tenders: number;
  total: number;
  correct: number;
  corrected: number;
  unsure: number;
  next: LabelLink | null;
  unclear: LabelLink[];
}

export interface LabelPlace {
  name: string;
  label: string;
  page: number;
  named: boolean;
  image: boolean;
  excerpt: string;
  text: string;
}

export type LabelResult = "correct" | "corrected" | "unsure";

export interface LabelQuestion extends LabelLink {
  title: string;
  buyer: string;
  value: string | null;
  page: number | null;
  quote: string | null;
  quote_en: string | null;
  unclear: string | null;
  notes: string | null;
  check: { result: LabelResult; at: string; draft?: [string, number] | null } | null;
  number: number;
  total: number;
  checked: number;
  places: LabelPlace[];
  previous: LabelLink | null;
  next: LabelLink | null;
}

export interface Mark {
  box: [number, number, number, number];
  value: boolean;
}

export type MissingKind =
  "not_visited" | "no_link" | "rules" | "blocked" | "not_yet" | "no_answer" | "not_found" | "no_files";

export interface MissingDocuments {
  tender_id: string;
  title: string | null;
  buyer: string | null;
  deadline: string | null;
  kind: MissingKind;
  page: string | null;
  bid_status: BidStatus | null;
}

export interface MissingList {
  items: MissingDocuments[];
  total: number;
  counts: { person: number; update: number };
}

export interface WinningOffer {
  /** Null when the notice does not say who won which lot. */
  amount: number | null;
  members: { name: string; code: string; person: boolean }[];
}

/** One past result, with the public notice it comes from. */
export interface Award {
  source: "anac" | "ted";
  notice: string;
  published: string;
  title: string;
  cig: string;
  buyer: string;
  cpv: string;
  region: string | null;
  estimated: number | null;
  price: number | null;
  discount: number | null;
  framework: boolean;
  offers: number | null;
  winners: WinningOffer[];
  ends: string | null;
  ends_from: "" | "stated" | "calculated";
  url: string;
}

export interface MarketOverview {
  covered: Record<string, { since: string; until: string }>;
  numbers: {
    awards: number;
    value: number;
    without_price: number;
    discount: number | null;
    discounts: number;
  };
  winners: { key: string; name: string; wins: number; alone: number; value: number; buyers: number; last: string }[];
  buyers: { key: string; name: string; awards: number; value: number; last: string }[];
  awards: Award[];
}

export interface AwardHistory extends MarketOverview {
  years: Record<string, number>;
}

/** A market survey or a plan, before the call for tenders. */
export interface EarlyNotice {
  notice: string;
  kind: "survey" | "plan";
  published: string;
  deadline: string | null;
  title: string;
  buyer: string;
  cpv: string;
  region: string | null;
  value: number | null;
  documents: string;
  url: string;
}
