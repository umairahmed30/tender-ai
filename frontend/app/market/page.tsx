import { Building2, CalendarClock, ExternalLink, Megaphone, ScrollText, Trophy } from "lucide-react";

import { useT } from "#i18n";
import { AwardList, BuyerList, MarketNumbers, WinnerList } from "@/components/market/awards";
import { Card } from "@/components/ui/card";
import { LoadProblem } from "@/components/ui/load-problem";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { attempt, getCatalogue, getCompanies, getEarly, getEnding, getMarket } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";
import { apiQuery, readFilter, type View, VIEWS } from "@/lib/market";
import { tidyName } from "@/lib/titles";
import type { EarlyNotice } from "@/lib/types";

export const generateMetadata = pageTitle("Market");

const ICONS = { winners: Trophy, ending: CalendarClock, early: Megaphone };

/** Past results, contracts that end soon, and notices that come before a call. */
export default async function MarketPage({ searchParams }: PageProps<"/market">) {
  const t = await getT();
  const [companies, catalogue] = await Promise.all([attempt(getCompanies()), attempt(getCatalogue())]);
  const company = "data" in companies ? companies.data[0] : undefined;
  const filter = readFilter(await searchParams, company);
  const query = apiQuery(filter, company);
  const link = (view: View) => `/market?${new URLSearchParams({ view, work: filter.work, region: filter.region })}`;
  const kept = `&${new URLSearchParams({ work: filter.work, region: filter.region })}`;
  return (
    <div className="page market">
      <div className="page-head">
        <h1>{t("Market")}</h1>
        <Segmented
          label={t("View")}
          options={(Object.keys(VIEWS) as View[]).map((view) => ({
            href: link(view),
            name: t(VIEWS[view]),
            on: view === filter.view,
            icon: ICONS[view],
          }))}
        />
      </div>
      {"data" in catalogue && (
        <form className="panel market-filter" action="/market">
          <input type="hidden" name="view" value={filter.view} />
          <label>
            <span>{t("Kind of work")}</span>
            <select name="work" defaultValue={filter.work}>
              {company && <option value="company">{t("Like {0}", company.name)}</option>}
              <option value="all">{t("All kinds of work")}</option>
              {catalogue.data.services.map(({ name }) => (
                <option key={name} value={name}>
                  {t(name)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>{t("Region")}</span>
            <select name="region" defaultValue={filter.region}>
              <option value="">{t("All of Italy")}</option>
              {catalogue.data.regions.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
          <button type="submit" className="button">
            {t("Show")}
          </button>
        </form>
      )}
      {filter.view === "winners" && <Winners query={query} kept={kept} />}
      {filter.view === "ending" && <Ending query={query} />}
      {filter.view === "early" && <Early query={query} />}
    </div>
  );
}

async function Winners({ query, kept }: { query: URLSearchParams; kept: string }) {
  const t = await getT();
  const result = await attempt(getMarket(query));
  if ("error" in result)
    return <LoadProblem title={t("The market data did not load")} message={result.error.message} />;
  const data = result.data;
  if (!data.numbers.awards) return <Nothing read={"results" in data.covered || "ted" in data.covered} />;
  return (
    <>
      <section className="panel">
        <MarketNumbers data={data} />
      </section>
      <div className="market-columns">
        <Card title={t("Who wins most often")} icon={Trophy}>
          <WinnerList winners={data.winners} query={kept} />
        </Card>
        <Card title={t("Who spends most")} icon={Building2}>
          <BuyerList buyers={data.buyers} query={kept} />
        </Card>
      </div>
      <Card title={t("Latest results")} icon={ScrollText}>
        <AwardList awards={data.awards} />
      </Card>
    </>
  );
}

async function Ending({ query }: { query: URLSearchParams }) {
  const t = await getT();
  const result = await attempt(getEnding(query));
  if ("error" in result)
    return <LoadProblem title={t("The market data did not load")} message={result.error.message} />;
  if (!result.data.length) return <Nothing read />;
  return (
    <Card title={t("Contracts that end within a year")} icon={CalendarClock}>
      <p className="hint">
        {t(
          "The buyer may look for a new supplier before the end, or extend the contract. Only notices on TED say how long a contract lasts, so many are missing here.",
        )}
      </p>
      <AwardList awards={result.data} ending />
    </Card>
  );
}

const EARLY: Record<EarlyNotice["kind"], string> = { survey: "Market survey", plan: "Plan" };

async function Early({ query }: { query: URLSearchParams }) {
  const t = await getT();
  const result = await attempt(getEarly(query));
  if ("error" in result)
    return <LoadProblem title={t("The market data did not load")} message={result.error.message} />;
  if (!result.data.length) return <Nothing read />;
  return (
    <Card title={t("Before the call for tenders")} icon={Megaphone}>
      <p className="hint">
        {t(
          "In a market survey, companies say that they are interested. Buyers often invite only those. Read the notice.",
        )}
      </p>
      <ul className="award-list">
        {result.data.map((item) => (
          <li key={item.notice}>
            <div>
              <strong lang="it">{item.title}</strong>
              <span className="hint">
                {tidyName(item.buyer)}
                {item.region && `, ${item.region}`}
              </span>
              <EarlyLinks item={item} />
            </div>
            <div className="award-numbers">
              <span className="tag">{t(EARLY[item.kind])}</span>
              {item.deadline && <strong>{t("Answer by {0}", formatDate(t, item.deadline))}</strong>}
              {item.value !== null && <span>{formatMoney(t, item.value, "EUR")}</span>}
              <span className="hint">{t("Published {0}", formatDate(t, item.published))}</span>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function EarlyLinks({ item }: { item: EarlyNotice }) {
  const t = useT();
  return (
    <span className="lot-values">
      <a href={item.url} target="_blank" rel="noopener noreferrer" className="cite">
        <ExternalLink aria-hidden="true" />
        {t("Official notice")}
      </a>
      {item.documents && (
        <a href={item.documents} target="_blank" rel="noopener noreferrer">
          {t("Open buyer page")}
        </a>
      )}
    </span>
  );
}

function Nothing({ read }: { read: boolean }) {
  const t = useT();
  return (
    <Problem title={t("Nothing here")}>
      {read
        ? t("Nothing fits this choice in the saved notices. Try another kind of work or all of Italy.")
        : t("Results of past tenders come with the next update. Press “Update now” under What's new.")}
    </Problem>
  );
}
