import {
  Banknote,
  Building2,
  CalendarClock,
  CalendarPlus,
  CircleCheck,
  CircleX,
  Crosshair,
  ExternalLink,
  FileText,
  Gavel,
  ListChecks,
  NotebookText,
  Printer,
  TriangleAlert,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { rich, useT } from "#i18n";
import { BidCard } from "@/components/bids/bid-card";
import { Checklist } from "@/components/bids/checklist";
import { Card } from "@/components/ui/card";
import { CompanyCheck } from "@/components/tenders/company-check";
import { HideButton } from "@/components/tenders/hide-button";
import { InShort } from "@/components/tenders/in-short";
import { Lots } from "@/components/tenders/lots";
import { attempt, getCompanies } from "@/lib/api";
import { getT } from "@/lib/i18n/server";
import { summarize } from "@/lib/summary";
import { DecisionStrip } from "@/components/tenders/decision-strip";
import { BuyerHistory } from "@/components/market/buyer-history";
import { HistoryCard } from "@/components/review/history-card";
import { KindTag } from "@/components/tenders/kind-tag";
import { NoticeId } from "@/components/tenders/notice-id";
import { ProgressBar } from "@/components/ui/progress-bar";
import { isOpenConflict, RESULTS, showValue } from "@/lib/checks";
import { daysLeft, leftText, showDuration, formatDate, formatMoney } from "@/lib/format";
import { TenderProblem } from "@/components/tenders/tender-problem";
import { describeConflicts } from "@/lib/overview";
import { loadTender } from "@/lib/tender";
import { SOURCES, sourceOf } from "@/lib/source";
import { regionNames, splitTitle, tidyName, tidyTitle } from "@/lib/titles";
import type { Check, Clause, TenderDetail } from "@/lib/types";

// The overview shows the start of each list. The rest is one click away.
const FIRST = 4;

export async function generateMetadata({ params }: PageProps<"/tenders/[id]">): Promise<Metadata> {
  const t = await getT();
  const result = await loadTender(params);
  return { title: "data" in result ? splitTitle(result.data.title, result.data.buyer).name : t("Tender") };
}

/** The overview of one tender, with the start of each list. The rest is one click away. */
export default async function TenderPage({ params }: PageProps<"/tenders/[id]">) {
  const t = await getT();
  const result = await loadTender(params);
  if ("error" in result) return <TenderProblem message={result.error.message} />;
  const tender = result.data;
  const base = `/tenders/${encodeURIComponent(tender.tender_id)}`;
  const { category, name } = splitTitle(tender.title, tender.buyer);
  const region = regionNames(t, tender.place_of_performance);
  const rules = tender.eligibility.length + tender.penalties.length + tender.award.length;
  const { progress } = tender;
  const conflicts = tender.facts.filter(isOpenConflict);
  const moves = tender.history.length - 1;
  const companies = await attempt(getCompanies());
  const company = "data" in companies ? (companies.data[0] ?? null) : null;
  return (
    <article className="overview">
      <header className="detail-head">
        <h1 lang="it" title={tender.title ?? undefined}>
          {name}
        </h1>
        <p>
          {tidyName(tender.buyer ?? "")}
          <KindTag kind={tender.kind} />
          <NoticeId id={tender.tender_id} />
        </p>
        <div className="detail-actions">
          <Link href={`${base}/report`} className="button">
            <Printer aria-hidden="true" />
            {t("Page to print")}
          </Link>
          {(!tender.bid || tender.hidden) && (
            <HideButton id={tender.tender_id} name={name} hidden={tender.hidden} full />
          )}
        </div>
      </header>

      <DecisionStrip tender={tender} base={base} />

      {conflicts.length > 0 && (
        <section id="conflicts" className="conflicts" aria-label={t("Conflicts")}>
          <TriangleAlert aria-hidden="true" />
          <div>
            <h2>
              {t("{0}: the documents and the official notice do not agree", describeConflicts(t, conflicts.length))}
            </h2>
            <ul>
              {conflicts.map((fact) => (
                <li key={fact.key}>
                  {rich(
                    t,
                    "{0}: the documents say {1}, the notice says {2}.",
                    t(fact.title),
                    <strong>{showValue(t, fact.kind, fact.detail)}</strong>,
                    <strong>{fact.official && showValue(t, fact.kind, fact.official)}</strong>,
                  )}{" "}
                  <Link href={`${base}/requirements?r=${fact.key}`}>{t("See the page")}</Link>
                </li>
              ))}
            </ul>
            {conflicts.some((fact) => fact.kind === "deadline") && (
              <p className="conflict-advice">
                <strong>{t("Ask the buyer which one is right, and work to the earlier date until then.")}</strong>
              </p>
            )}
          </div>
        </section>
      )}

      <div className="detail-columns">
        <div className="stack">
          <InShort
            summary={summarize(t, tender, company?.profile ?? null)}
            base={base}
            company={company?.name ?? null}
          />
          {company && <CompanyCheck tender={tender} company={company.name} base={base} />}
          {tender.bid && <Checklist tender={tender} base={base} />}
          <Card title={t("Details")} icon={NotebookText}>
            <dl className="facts">
              <Fact label={t("Estimated value")}>{formatMoney(t, tender.estimated_value, tender.currency)}</Fact>
              <Fact label={t("Duration")}>
                {tender.durations.map((value) => showDuration(t, value)).join(", ") || t("Not stated")}
              </Fact>
              <Fact label={t("Published")}>{formatDate(t, tender.publication_date?.slice(0, 10))}</Fact>
              {category && (
                <Fact label={t("Kind of work")}>
                  <span lang="it">{category}</span>
                </Fact>
              )}
              {region && <Fact label={t("Region")}>{region}</Fact>}
              {tender.cig.length > 0 && (
                <Fact label={tender.cig.length > 1 ? t("CIG codes ({0})", tender.cig.length) : t("CIG code")}>
                  <span className="code">
                    {tender.cig.slice(0, 3).join(", ")}
                    {tender.cig.length > 3 && " …"}
                  </span>
                </Fact>
              )}
              <Fact label={t("CPV codes")}>
                <span className="code">{tender.cpv_codes.join(", ") || t("Not recorded")}</span>
              </Fact>
            </dl>
          </Card>

          {tender.document_count > 0 && (
            <Card
              title={t("Requirements")}
              icon={ListChecks}
              aside={progress.total > 0 && <ProgressBar progress={progress} />}
            >
              <Rules
                title={t("Who can bid")}
                clauses={tender.eligibility}
                base={base}
                empty={t("No clear rule found. There may still be one, so check the files.")}
              />
              <Rules
                title={t("Penalties")}
                clauses={tender.penalties}
                base={base}
                empty={t("No clear penalty found. There may still be one, so check the contract terms.")}
              />
              <Rules
                title={t("How the winner is chosen")}
                clauses={tender.award}
                base={base}
                empty={t("Not found in the documents. Look for “criterio di aggiudicazione”.")}
              />
              {rules > 0 && (
                <Link href={`${base}/requirements`} className="button primary">
                  {t("Check them in the documents")}
                </Link>
              )}
            </Card>
          )}

          <Lots tender={tender} base={base} />

          {tender.description && (
            <Card title={t("Description")} icon={FileText}>
              <p className="detail-text" lang="it">
                {tidyTitle(tender.description, tender.buyer ?? "")}
              </p>
            </Card>
          )}
          {tender.requirements.length > 0 && (
            <Card title={t("Requirements in the notice")} icon={Gavel}>
              <TextList items={tender.requirements} />
            </Card>
          )}
          {tender.guarantee.length > 0 && (
            <Card title={t("Bid guarantee")} icon={Banknote}>
              <TextList items={tender.guarantee} />
            </Card>
          )}
        </div>

        <aside className="stack">
          <Card title={t("Deadline")} icon={CalendarClock} className="deadline-card">
            <Deadline value={tender.deadline_at || tender.deadline} />
            {(daysLeft(tender.deadline_at || tender.deadline) ?? -1) >= 0 && (
              <a className="button to-calendar" href={`/api${base}/calendar`} download>
                <CalendarPlus aria-hidden="true" />
                {t("Add to calendar")}
              </a>
            )}
            {moves > 0 && (
              <>
                <h3 className="eyebrow">{moves === 1 ? t("Moved once") : t("Moved {0} times", moves)}</h3>
                <ol className="timeline">
                  {tender.history.map((step, index) => (
                    <li key={step.notice} className={index === moves ? "current" : undefined}>
                      <strong>{formatDate(t, step.deadline)}</strong>
                      {index === moves && <span className="tag new">{t("Current")}</span>}
                      <span className="hint">
                        {t("Published {0},", formatDate(t, step.published))} <span className="code">{step.notice}</span>
                      </span>
                    </li>
                  ))}
                </ol>
              </>
            )}
            {tender.deadlines.length > 1 && (
              <>
                <h3 className="eyebrow">{t("By lot")}</h3>
                <TextList items={tender.deadlines.map((date) => formatDate(t, date))} />
              </>
            )}
          </Card>
          <BidCard key={tender.tender_id} tender={tender} />
          <Buyer tender={tender} />
          {tender.buyer && (
            <Suspense>
              <BuyerHistory buyer={tender.buyer} />
            </Suspense>
          )}
          <HistoryCard entries={tender.activity} />
        </aside>
      </div>
    </article>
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
  const t = useT();
  const days = daysLeft(value);
  const state = days === null ? "unknown" : days < 0 ? "closed" : days <= 7 ? "soon" : "open";
  return (
    <p className="deadline" data-state={state}>
      <strong>{formatDate(t, value)}</strong>
      <span>
        {days === null && t("The notice gives no date that we can read.")}
        {days !== null && days < 0 && t("The deadline has passed")}
        {days === 0 && t("Closes today, Italian time")}
        {days !== null && days > 0 && t("{0}, Italian time", leftText(t, days))}
      </span>
    </p>
  );
}

function Rules({ title, clauses, base, empty }: { title: string; clauses: Clause[]; base: string; empty: string }) {
  const t = useT();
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
                <span className="muted">{t(clause.title)}</span>
                <strong>{t(clause.detail)}</strong>
              </span>
              <span className="rule-side">
                {clause.check && <CheckMark check={clause.check} />}
                <span className="cite">
                  <Crosshair aria-hidden="true" />
                  <span>{clause.source}</span> {t("p. {0}", clause.page)}
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {clauses.length > FIRST && (
        <Link href={`${base}/requirements?r=${clauses[FIRST]!.key}`}>{t("{0} more", clauses.length - FIRST)}</Link>
      )}
    </div>
  );
}

function CheckMark({ check }: { check: Check }) {
  const t = useT();
  const good = check.result !== "wrong";
  const Icon = good ? CircleCheck : CircleX;
  return (
    <span className="badge" data-state={good ? "verified" : "wrong"} title={check.note || undefined}>
      <Icon aria-hidden="true" />
      {t(RESULTS[check.result].badge)}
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
  const t = useT();
  const link = tender.buyer_pages.find((address) => /^https?:\/\//i.test(address));
  return (
    <Card title={t("Buyer")} icon={Building2}>
      <p>
        <strong>{tidyName(tender.buyer ?? "") || t("Not recorded")}</strong>
      </p>
      {link && (
        <a className="button" href={link} target="_blank" rel="noopener noreferrer">
          {t("Open buyer page")}
          <ExternalLink aria-hidden="true" />
        </a>
      )}
      {tender.notice_url && (
        <p>
          <a href={tender.notice_url} target="_blank" rel="noopener noreferrer">
            {t("Official notice on {0}", SOURCES[sourceOf(tender.tender_id)])}
          </a>
        </p>
      )}
      <p className="hint">
        {tender.document_count > 0
          ? t("The saved files may be incomplete, so check there for later notices.")
          : t("Download the documents there, then add them under Files.")}
      </p>
    </Card>
  );
}
