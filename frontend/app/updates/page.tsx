import Link from "next/link";

import { rich } from "#i18n";
import { CompanyNews } from "@/components/company/company-news";
import { NewMatches } from "@/components/company/new-matches";
import { LoadProblem } from "@/components/ui/load-problem";
import { Segmented } from "@/components/ui/segmented";
import { UpdateButton } from "@/components/company/update-button";
import { UpdateProgress } from "@/components/ui/update-progress";
import { attempt, getAlerts, getCatalogue, getUpdates } from "@/lib/api";
import { countOf, formatDate } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";
import { splitTitle, tidyName } from "@/lib/titles";

export const generateMetadata = pageTitle("What's new");

const PERIODS = [
  { days: 1, label: "Today" },
  { days: 3, label: "3 days" },
  { days: 7, label: "7 days" },
];

/** What the last updates brought, the news for each company, and the button to update now. */
export default async function UpdatesPage({ searchParams }: PageProps<"/updates">) {
  const t = await getT();
  const wanted = Number((await searchParams).days);
  const days = PERIODS.some((period) => period.days === wanted) ? wanted : 7;
  const [updates, catalogue, alerts] = await Promise.all([
    attempt(getUpdates(days)),
    attempt(getCatalogue()),
    attempt(getAlerts(days)),
  ]);
  if ("error" in updates) return <LoadProblem title={t("Updates are not available")} message={updates.error.message} />;
  if ("error" in catalogue)
    return <LoadProblem title={t("Updates are not available")} message={catalogue.error.message} />;
  if ("error" in alerts) return <LoadProblem title={t("Updates are not available")} message={alerts.error.message} />;
  const { since, running, progress, stopped, added, moved, last_run: last } = updates.data;

  return (
    <div className="page updates">
      <div className="page-head">
        <h1>{t("What's new")}</h1>
        <Segmented
          label={t("Period")}
          options={PERIODS.map((period) => ({
            href: `/updates?days=${period.days}`,
            name: t(period.label),
            on: period.days === days,
          }))}
        />
      </div>

      <section className="panel update-status">
        <div>
          {running && <UpdateProgress progress={progress} />}
          {stopped && (
            <p>
              {rich(
                t,
                "{0}, at step {1} of {2}. Its finished work is saved. Start an update to go on from there.",
                <strong>{t("The newest update was stopped before the end")}</strong>,
                stopped.number,
                stopped.steps,
              )}
            </p>
          )}
          <p className={running || stopped ? "hint" : undefined}>
            {last
              ? t(
                  "Last complete update {0} (Italian time): {1}, new documents for {2}, {3}.",
                  formatDate(t, last.finished_at),
                  countOf(t, last.added, "new tender"),
                  countOf(t, last.documents, "tender"),
                  last.moved ? countOf(t, last.moved, "new deadline change") : t("no new deadline changes"),
                )
              : t("No update has finished yet.")}
          </p>
          {last?.problems.map((problem) => (
            <p key={problem} className="hint">
              {t(problem)}
            </p>
          ))}
        </div>
        <UpdateButton running={running} />
      </section>

      <section>
        <h2>{alerts.data.length > 1 ? t("For your companies") : t("For your company")}</h2>
        {alerts.data.length ? (
          alerts.data.map((company) => <CompanyNews key={company.id} company={company} />)
        ) : (
          <NewMatches key={since} since={since} catalogue={catalogue.data} />
        )}
      </section>

      <section>
        <h2>{t("Deadlines that moved")}</h2>
        {moved.length > 0 && (
          <p className="hint">
            {t(
              days === 1
                ? "Official changes published today, including ones found by earlier updates."
                : "Official changes published in the last {0} days, including ones found by earlier updates.",
              days,
            )}
          </p>
        )}
        {moved.length ? (
          <ul className="moved-list">
            {moved.map((item) => (
              <li key={item.tender_id}>
                <p className="moved-dates">
                  <s>{formatDate(t, item.before)}</s>
                  <strong>{formatDate(t, item.after)}</strong>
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
          <p className="hint">{t("No open tender had an official change in this period.")}</p>
        )}
      </section>

      <section>
        <h2>{t("All new tenders")}</h2>
        {added ? (
          <p>
            <Link href={`/tenders?days=${days}`}>
              {t("See {0} added in this period", countOf(t, added, "open tender"))}
            </Link>
          </p>
        ) : (
          <p className="hint">{t("No open tenders were added in this period.")}</p>
        )}
      </section>
    </div>
  );
}
