import type { Metadata } from "next";
import Link from "next/link";

import { CompanyNews } from "@/components/company/company-news";
import { NewMatches } from "@/components/company/new-matches";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { UpdateButton } from "@/components/company/update-button";
import { attempt, getAlerts, getCatalogue, getUpdates } from "@/lib/api";
import { formatCount, formatDate } from "@/lib/format";
import { splitTitle, tidyName } from "@/lib/titles";

export const metadata: Metadata = { title: "What's new" };

const PERIODS = [
  { days: 1, label: "Today" },
  { days: 3, label: "3 days" },
  { days: 7, label: "7 days" },
];

export default async function UpdatesPage({ searchParams }: PageProps<"/updates">) {
  const wanted = Number((await searchParams).days);
  const days = PERIODS.some((period) => period.days === wanted) ? wanted : 7;
  const [updates, catalogue, alerts] = await Promise.all([
    attempt(getUpdates(days)),
    attempt(getCatalogue()),
    attempt(getAlerts(days)),
  ]);
  if ("error" in updates) return <Problem title="Updates are not available">{updates.error.message}</Problem>;
  if ("error" in catalogue) return <Problem title="Updates are not available">{catalogue.error.message}</Problem>;
  if ("error" in alerts) return <Problem title="Updates are not available">{alerts.error.message}</Problem>;
  const { since, running, progress, stopped, added, moved, last_run: last } = updates.data;

  return (
    <div className="page updates">
      <div className="page-head">
        <h1>What&apos;s new</h1>
        <Segmented
          label="Period"
          options={PERIODS.map((period) => ({
            href: `/updates?days=${period.days}`,
            name: period.label,
            on: period.days === days,
          }))}
        />
      </div>

      <section className="panel update-status">
        <div>
          {running && (
            <p>
              <strong>
                {progress ? `Step ${progress.number} of ${progress.steps}: ${progress.name}` : "Starting the update"}
              </strong>
              {progress?.total ? `, ${formatCount(progress.done ?? 0)} of ${count(progress.total, "tender")}` : ""}
            </p>
          )}
          {stopped && (
            <p>
              <strong>The newest update was stopped before the end</strong>, at step {stopped.number} of {stopped.steps}
              . Its finished work is saved. Start an update to go on from there.
            </p>
          )}
          <p className={running || stopped ? "hint" : undefined}>
            {last
              ? `Last complete update ${formatDate(last.finished_at)} (Italian time): ${count(last.added, "new tender")}, new documents for ${count(last.documents, "tender")}, ${last.moved ? count(last.moved, "new deadline change") : "no new deadline changes"}.`
              : "No update has finished yet."}
          </p>
          {last?.problems.map((problem) => (
            <p key={problem} className="hint">
              {problem}
            </p>
          ))}
        </div>
        <UpdateButton running={running} />
      </section>

      <section>
        <h2>{alerts.data.length > 1 ? "For your companies" : "For your company"}</h2>
        {alerts.data.length ? (
          alerts.data.map((company) => <CompanyNews key={company.id} company={company} />)
        ) : (
          <NewMatches key={since} since={since} catalogue={catalogue.data} />
        )}
      </section>

      <section>
        <h2>Deadlines that moved</h2>
        {moved.length > 0 && (
          <p className="hint">
            Official changes published {days === 1 ? "today" : `in the last ${days} days`}, including ones found by
            earlier updates.
          </p>
        )}
        {moved.length ? (
          <ul className="moved-list">
            {moved.map((item) => (
              <li key={item.tender_id}>
                <p className="moved-dates">
                  <s>{formatDate(item.before)}</s>
                  <strong>{formatDate(item.after)}</strong>
                </p>
                <div>
                  <Link href={`/tenders/${encodeURIComponent(item.tender_id)}`} prefetch={false} lang="it">
                    {splitTitle(item.title, item.buyer).name}
                  </Link>
                  <p className="muted">{tidyName(item.buyer ?? "")}</p>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="hint">No open tender had an official change in this period.</p>
        )}
      </section>

      <section>
        <h2>All new tenders</h2>
        {added ? (
          <p>
            <Link href={`/?days=${days}`}>See {count(added, "open tender")} added in this period</Link>
          </p>
        ) : (
          <p className="hint">No open tenders were added in this period.</p>
        )}
      </section>
    </div>
  );
}

function count(number: number, name: string): string {
  return `${formatCount(number)} ${name}${number === 1 ? "" : "s"}`;
}
