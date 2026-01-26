import { rich, useT } from "#i18n";
import { getT, pageTitle } from "@/lib/i18n/server";
import { taskTitle } from "@/lib/tasks";
import { CompanyCheck } from "@/components/tenders/company-check";
import { InShort } from "@/components/tenders/in-short";
import { Lots } from "@/components/tenders/lots";
import { TenderProblem } from "@/components/tenders/tender-problem";
import { PrintButton } from "@/components/ui/print-button";
import { attempt, getCompanies } from "@/lib/api";
import { STATUS_NAMES } from "@/lib/bids";
import { type Finding, findingGroups, isOpenConflict, RESULTS, showValue } from "@/lib/checks";
import { fitText } from "@/lib/fit";
import { showDuration, formatDate, formatMoney, romeNow } from "@/lib/format";
import { summarize } from "@/lib/summary";
import { loadTender } from "@/lib/tender";
import { regionNames, splitTitle, tidyName } from "@/lib/titles";

export const generateMetadata = pageTitle("Page to print");

/** One tender on paper: the summary, every rule with its source, and the checklist. */
export default async function ReportPage({ params }: PageProps<"/tenders/[id]/report">) {
  const t = await getT();
  const result = await loadTender(params);
  if ("error" in result) return <TenderProblem message={result.error.message} />;
  const tender = result.data;
  const companies = await attempt(getCompanies());
  const company = "data" in companies ? (companies.data[0] ?? null) : null;
  const { category, name } = splitTitle(tender.title, tender.buyer);
  const base = `/tenders/${encodeURIComponent(tender.tender_id)}`;
  const facts: [string, string][] = [
    [t("Buyer"), tidyName(tender.buyer ?? "") || t("Not recorded")],
    [t("Deadline"), t("{0}, Italian time", formatDate(t, tender.deadline_at || tender.deadline))],
    [t("Estimated value"), formatMoney(t, tender.estimated_value, tender.currency)],
    [t("Duration"), tender.durations.map((value) => showDuration(t, value)).join(", ") || t("Not stated")],
    [t("Region"), regionNames(t, tender.place_of_performance) || t("Not stated")],
    [t("Kind of work"), category || t("Not recorded")],
    [t("Notice"), [tender.tender_id, ...tender.cig.slice(0, 5).map((cig) => t("CIG {0}", cig))].join(", ")],
    ...(tender.bid ? ([[t("Your bid"), t(STATUS_NAMES[tender.bid.status])]] as [string, string][]) : []),
    ...(company && fitText(t, tender.fit)
      ? ([[t("Fit"), t("{0} for {1}. An automatic guess, not proof", fitText(t, tender.fit), company.name)]] as [
          string,
          string,
        ][])
      : []),
  ];
  return (
    <article className="report">
      <div className="report-bar">
        <PrintButton />
        <p className="hint">{t("The menu and the buttons are left out on paper.")}</p>
      </div>
      <div className="report-page">
        <h1 lang="it">{name}</h1>
        <dl className="report-facts">
          {facts.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <InShort
          summary={summarize(t, tender, company?.profile ?? null)}
          base={base}
          company={company?.name ?? null}
          all
        />
        {company && <CompanyCheck tender={tender} company={company.name} base={base} />}
        <section>
          <h2>{t("Requirements with their sources")}</h2>
          <p className="hint">{t("Found automatically, so some may be missing. Read the page, then mark each one.")}</p>
          {findingGroups(tender).map(({ title, items, empty }) => (
            <div key={title} className="report-group">
              <h3>{t(title)}</h3>
              {items.length ? (
                <ul>
                  {items.map((item, index) => (
                    <Item key={item.key || index} item={item} />
                  ))}
                </ul>
              ) : (
                <p className="hint">{t(empty)}</p>
              )}
            </div>
          ))}
        </section>
        <Lots tender={tender} base={base} all />
        {tender.bid && (
          <section>
            <h2>{t("Checklist")}</h2>
            {tender.tasks.length ? (
              <ul className="report-tasks">
                {tender.tasks.map((task) => (
                  <li key={task.id}>
                    <span aria-hidden="true">{task.done_at ? "☑" : "☐"}</span>
                    <span>
                      <span className="sr-only">{task.done_at ? t("Done: ") : t("To do: ")}</span>
                      {taskTitle(t, task)}
                      {task.detail && `: ${t(task.detail)}`}
                    </span>
                    <span>{[task.person, task.due && formatDate(t, task.due)].filter(Boolean).join(", ")}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="hint">{t("No tasks yet.")}</p>
            )}
            {tender.bid.notes && (
              <>
                <h3>{t("Notes")}</h3>
                <p className="report-notes">{tender.bid.notes}</p>
              </>
            )}
          </section>
        )}
        <footer>
          <p>
            {t(
              "Tender AI, {0} (Italian time). A drafting aid, not legal advice. Always check the buyer's documents before you bid.",
              formatDate(t, romeNow()),
            )}
          </p>
          {tender.notice_url && <p>{t("Official notice: {0}", tender.notice_url)}</p>}
        </footer>
      </div>
    </article>
  );
}

function Item({ item }: { item: Finding }) {
  const t = useT();
  const official = item.official && showValue(t, item.kind, item.official);
  if (!item.key) {
    return (
      <li>
        <p>
          <strong>
            {t(item.title)}: {official || t("Not stated")}
          </strong>
        </p>
        <p className="hint">{official ? t("From the official notice. Not found in the documents.") : t("Not found")}</p>
      </li>
    );
  }
  return (
    <li>
      <p>
        <strong>
          {t(item.title)}: {showValue(t, item.kind, item.detail)}
        </strong>{" "}
        <span className="report-check">
          {item.check
            ? `${t(RESULTS[item.check.result].done)}${item.check.person ? t(" by {0}", item.check.person) : ""}`
            : t("Not checked by a person")}
        </span>
      </p>
      {isOpenConflict(item) && (
        <p className="report-conflict">
          {rich(
            t,
            "Conflict: the official notice says {0}. Ask the buyer which one is right{1}.",
            official,
            item.kind === "deadline" && t(", and work to the earlier date until then"),
          )}
        </p>
      )}
      {item.check?.note && <p>{t("Note: {0}", item.check.note)}</p>}
      <blockquote lang="it">{item.excerpt}</blockquote>
      <p className="hint">
        {item.source}, {t("p. {0}", item.page)}
      </p>
    </li>
  );
}
