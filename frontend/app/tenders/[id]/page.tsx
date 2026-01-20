import {
  Banknote,
  Building2,
  CalendarClock,
  ChevronRight,
  CircleCheck,
  CircleX,
  Crosshair,
  ExternalLink,
  FileText,
  FolderCheck,
  FolderOpen,
  Gavel,
  ListChecks,
  NotebookText,
  TriangleAlert,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { BidCard } from "@/components/bids/bid-card";
import { Card } from "@/components/ui/card";
import { HistoryCard } from "@/components/review/history-card";
import { NoticeId } from "@/components/tenders/notice-id";
import { ProgressBar } from "@/components/ui/progress-bar";
import { isOpenConflict, RESULTS, showValue } from "@/lib/checks";
import { daysLeft, documentCount, englishDuration, formatCount, formatDate, formatMoney } from "@/lib/format";
import { loadTender } from "@/lib/tender";
import { SOURCES, sourceOf } from "@/lib/source";
import { regionNames, splitTitle, tidyName, tidyTitle } from "@/lib/titles";
import type { Check, Clause, TenderDetail } from "@/lib/types";

// The overview shows the start of each list. The rest is one click away.
const FIRST = 4;

export async function generateMetadata({ params }: PageProps<"/tenders/[id]">): Promise<Metadata> {
  const result = await loadTender(params);
  return { title: "data" in result ? splitTitle(result.data.title, result.data.buyer).name : "Tender" };
}

export default async function TenderPage({ params }: PageProps<"/tenders/[id]">) {
  const result = await loadTender(params);
  if ("error" in result) return null;
  const tender = result.data;
  const base = `/tenders/${encodeURIComponent(tender.tender_id)}`;
  const { category, name } = splitTitle(tender.title, tender.buyer);
  const region = regionNames(tender.place_of_performance);
  const rules = tender.eligibility.length + tender.penalties.length;
  const { progress } = tender;
  const conflicts = tender.facts.filter(isOpenConflict);
  const moves = tender.history.length - 1;
  return (
    <article className="overview">
      <header className="detail-head">
        <h1 lang="it" title={tender.title ?? undefined}>
          {name}
        </h1>
        <p>
          {tidyName(tender.buyer ?? "")}
          <NoticeId id={tender.tender_id} />
        </p>
      </header>

      <div className="strips">
        <FilesStrip tender={tender} href={`${base}/files`} />
        <Link href={`${base}/requirements`} className="panel strip">
          <ListChecks
            aria-hidden="true"
            data-state={progress.total ? (progress.checked === progress.total ? "good" : "wait") : "none"}
          />
          <span>
            <strong>
              {progress.total ? `${progress.checked} of ${progress.total} checked` : "Nothing to check yet"}
            </strong>{" "}
            {progress.total ? "facts and rules from the documents" : "in the documents"}
          </span>
          <ChevronRight aria-hidden="true" />
        </Link>
      </div>

      {conflicts.length > 0 && (
        <section className="conflicts" aria-label="Conflicts">
          <TriangleAlert aria-hidden="true" />
          <div>
            <h2>The documents and the official notice do not agree</h2>
            <ul>
              {conflicts.map((fact) => (
                <li key={fact.key}>
                  {fact.title}: the documents say <strong>{showValue(fact.kind, fact.detail)}</strong>, the notice says{" "}
                  <strong>{fact.official && showValue(fact.kind, fact.official)}</strong>.{" "}
                  <Link href={`${base}/requirements?r=${fact.key}`}>See the page</Link>
                </li>
              ))}
            </ul>
            {conflicts.some((fact) => fact.kind === "deadline") && (
              <p>Ask the buyer which one is right, and work to the earlier date until then.</p>
            )}
          </div>
        </section>
      )}

      <div className="detail-columns">
        <div className="stack">
          <Card title="Summary" icon={NotebookText}>
            <dl className="facts">
              <Fact label="Estimated value">{formatMoney(tender.estimated_value, tender.currency)}</Fact>
              <Fact label="Duration">{tender.durations.map(englishDuration).join(", ") || "Not stated"}</Fact>
              <Fact label="Published">{formatDate(tender.publication_date?.slice(0, 10))}</Fact>
              {category && (
                <Fact label="Kind of work">
                  <span lang="it">{category}</span>
                </Fact>
              )}
              {region && <Fact label="Region">{region}</Fact>}
              {tender.cig.length > 0 && (
                <Fact label={tender.cig.length > 1 ? `CIG codes (${tender.cig.length})` : "CIG code"}>
                  <span className="code">
                    {tender.cig.slice(0, 3).join(", ")}
                    {tender.cig.length > 3 && " …"}
                  </span>
                </Fact>
              )}
              <Fact label="CPV codes">
                <span className="code">{tender.cpv_codes.join(", ") || "Not recorded"}</span>
              </Fact>
            </dl>
          </Card>

          {tender.document_count > 0 && (
            <Card
              title="Requirements"
              icon={ListChecks}
              aside={progress.total > 0 && <ProgressBar progress={progress} />}
            >
              <Rules
                title="Who can bid"
                clauses={tender.eligibility}
                base={base}
                empty="No clear rule found. There may still be one, so check the files."
              />
              <Rules
                title="Penalties"
                clauses={tender.penalties}
                base={base}
                empty="No clear penalty found. There may still be one, so check the contract terms."
              />
              {rules > 0 && (
                <Link href={`${base}/requirements`} className="button primary">
                  Check them in the documents
                </Link>
              )}
            </Card>
          )}

          {tender.description && (
            <Card title="Description" icon={FileText}>
              <p className="detail-text" lang="it">
                {tidyTitle(tender.description, tender.buyer ?? "")}
              </p>
            </Card>
          )}
          {tender.requirements.length > 0 && (
            <Card title="Requirements in the notice" icon={Gavel}>
              <TextList items={tender.requirements} />
            </Card>
          )}
          {tender.guarantee.length > 0 && (
            <Card title="Bid guarantee" icon={Banknote}>
              <TextList items={tender.guarantee} />
            </Card>
          )}
        </div>

        <aside className="stack">
          <Card title="Deadline" icon={CalendarClock}>
            <Deadline value={tender.deadline_at || tender.deadline} />
            {moves > 0 && (
              <>
                <h3 className="eyebrow">Moved {moves === 1 ? "once" : `${moves} times`}</h3>
                <ol className="timeline">
                  {tender.history.map((step, index) => (
                    <li key={step.notice} className={index === moves ? "current" : undefined}>
                      <strong>{formatDate(step.deadline)}</strong>
                      {index === moves && <span className="tag new">Current</span>}
                      <span className="hint">
                        Published {formatDate(step.published)}, <span className="code">{step.notice}</span>
                      </span>
                    </li>
                  ))}
                </ol>
              </>
            )}
            {tender.deadlines.length > 1 && (
              <>
                <h3 className="eyebrow">By lot</h3>
                <TextList items={tender.deadlines.map(formatDate)} />
              </>
            )}
          </Card>
          <BidCard key={tender.tender_id} tender={tender} />
          <Buyer tender={tender} />
          <HistoryCard entries={tender.activity} />
        </aside>
      </div>
    </article>
  );
}

function FilesStrip({ tender, href }: { tender: TenderDetail; href: string }) {
  const count = tender.document_count;
  const pages = tender.documents.reduce((sum, file) => sum + file.pages, 0);
  const Icon = count ? FolderCheck : FolderOpen;
  let rest = `with ${formatCount(pages)} pages read`;
  if (!count) rest = "is saved. Add the buyer's documents";
  else if (tender.reading) rest = "being read now";
  else if (tender.unread_documents) rest = `with ${tender.unread_documents} not read yet`;
  return (
    <Link href={href} className="panel strip">
      <Icon aria-hidden="true" data-state={count && !tender.unread_documents ? "good" : "wait"} />
      <span>
        <strong>{count ? documentCount(count) : "Only the public notice"}</strong> {rest}
      </span>
      <ChevronRight aria-hidden="true" />
    </Link>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Deadline({ value }: { value: string | null }) {
  const days = daysLeft(value);
  const state = days === null ? "unknown" : days < 0 ? "closed" : days <= 7 ? "soon" : "open";
  return (
    <p className="deadline" data-state={state}>
      <strong>{formatDate(value)}</strong>
      <span>
        {days === null && "The notice gives no date that we can read."}
        {days !== null && days < 0 && "The deadline has passed"}
        {days === 0 && "Closes today, Italian time"}
        {days !== null && days > 0 && `${days} ${days === 1 ? "day" : "days"} left, Italian time`}
      </span>
    </p>
  );
}

function Rules({ title, clauses, base, empty }: { title: string; clauses: Clause[]; base: string; empty: string }) {
  return (
    <div className="rules">
      <h3 className="eyebrow">
        {title} <span>{clauses.length}</span>
      </h3>
      {!clauses.length && <p className="hint">{empty}</p>}
      <ul>
        {clauses.slice(0, FIRST).map((clause, index) => (
          <li key={index}>
            <Link href={`${base}/requirements?r=${clause.key}`}>
              <span>
                <span className="muted">{clause.title}</span>
                <strong>{clause.detail}</strong>
              </span>
              <span className="rule-side">
                {clause.check && <CheckMark check={clause.check} />}
                <span className="cite">
                  <Crosshair aria-hidden="true" />
                  <span>{clause.source}</span> p. {clause.page}
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {clauses.length > FIRST && (
        <Link href={`${base}/requirements?r=${clauses[FIRST]!.key}`}>{clauses.length - FIRST} more</Link>
      )}
    </div>
  );
}

function CheckMark({ check }: { check: Check }) {
  const good = check.result !== "wrong";
  const Icon = good ? CircleCheck : CircleX;
  return (
    <span className="badge" data-state={good ? "verified" : "wrong"} title={check.note || undefined}>
      <Icon aria-hidden="true" />
      {RESULTS[check.result].badge}
    </span>
  );
}

function TextList({ items }: { items: string[] }) {
  return (
    <ul className="text-list">
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  );
}

function Buyer({ tender }: { tender: TenderDetail }) {
  const link = tender.buyer_pages.find((address) => /^https?:\/\//i.test(address));
  return (
    <Card title="Buyer" icon={Building2}>
      <p>
        <strong>{tidyName(tender.buyer ?? "") || "Not recorded"}</strong>
      </p>
      {link && (
        <a className="button" href={link} target="_blank" rel="noopener noreferrer">
          Open buyer page
          <ExternalLink aria-hidden="true" />
        </a>
      )}
      {tender.notice_url && (
        <p>
          <a href={tender.notice_url} target="_blank" rel="noopener noreferrer">
            Official notice on {SOURCES[sourceOf(tender.tender_id)]}
          </a>
        </p>
      )}
      <p className="hint">
        {tender.document_count > 0
          ? "The saved files may be incomplete, so check there for later notices."
          : "Download the documents there, then add them under Files."}
      </p>
    </Card>
  );
}
