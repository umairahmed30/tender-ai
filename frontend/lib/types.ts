// Shapes returned by the Python API (backend/tender_ai/api/models.py).

export type BidStatus = "interested" | "preparing" | "submitted" | "won" | "lost";

export interface TenderSummary {
  tender_id: string;
  title: string | null;
  buyer: string | null;
  publication_date: string | null;
  cpv_codes: string[];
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

export interface BidItem extends TenderSummary {
  bid: Bid;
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
export interface KeyFact extends Clause {
  state: FactState;
  official: string | null;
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

interface Signal {
  name: string;
  status: Status;
  detail: string;
  evidence: unknown[];
  weight: number;
}

export interface Match {
  tender_id: string;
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
}

export interface MatchResponse {
  profile: string;
  evaluated: number;
  summary: Partial<Record<Decision | "reject", number>>;
  results: Match[];
}

export interface Catalogue {
  services: { name: string; cpv: string[]; phrases: string[] }[];
  regions: string[];
  certificates: { name: string; about: string }[];
}

export interface Profile {
  name: string;
  services: Record<string, string[]>;
  cpv_prefixes?: string[];
  regions?: string[];
  certifications?: string[];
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
