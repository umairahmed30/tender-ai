import { Building2, CalendarRange, ScrollText, Trophy } from "lucide-react";
import Link from "next/link";

import { AwardList, BuyerList, MarketNumbers, WinnerList } from "@/components/market/awards";
import { Card } from "@/components/ui/card";
import { LoadProblem } from "@/components/ui/load-problem";
import { Problem } from "@/components/ui/problem";
import { attempt, getAwards, getCompanies } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";
import { apiQuery, readFilter } from "@/lib/market";
import { tidyName } from "@/lib/titles";

export const generateMetadata = pageTitle("Past results");

/** The past results of one buyer or one winner. */
export default async function AwardsPage({ searchParams }: PageProps<"/market/awards">) {
  const t = await getT();
  const asked = await searchParams;
  const buyer = typeof asked.buyer === "string" ? asked.buyer : "";
  const winner = typeof asked.winner === "string" ? asked.winner : "";
  const companies = await attempt(getCompanies());
  const company = "data" in companies ? companies.data[0] : undefined;
  // A link from a tender has no choice of work, and then everything of this buyer counts.
  const filter = readFilter({ ...asked, work: asked.work || "all" }, company);
  const query = apiQuery(filter, company);
  if (buyer) query.set("buyer", buyer);
  if (winner) query.set("winner", winner);
  query.set("months", "60");
  const result = await attempt(getAwards(query));
  if ("error" in result)
    return <LoadProblem title={t("The market data did not load")} message={result.error.message} />;
  const data = result.data;
  const own = data.winners.find((entry) => entry.key === winner);
  const name = tidyName(buyer || own?.name || winner);
  const back = `/market?${new URLSearchParams({ work: filter.work, region: filter.region })}`;
  const everything = `/market/awards?${new URLSearchParams({ ...(buyer ? { buyer } : { winner }), work: "all" })}`;
  return (
    <div className="page market">
      <div className="page-head">
        <div>
          <p className="hint">{buyer ? t("Past results of the buyer") : t("Past results of the winner")}</p>
          <h1>{name}</h1>
        </div>
        <Link href={back} className="button">
          {t("Market")}
        </Link>
      </div>
      {!data.numbers.awards ? (
        <Problem title={t("Nothing here")}>
          {t("No result with this name is saved. Other notices can write the name in another way.")}
        </Problem>
      ) : (
        <>
          <section className="panel">
            <MarketNumbers data={data} />
            {filter.work !== "all" && (
              <p>
                <Link href={everything}>{t("Show all kinds of work")}</Link>
              </p>
            )}
          </section>
          <div className="market-columns">
            {buyer ? (
              <Card title={t("Who wins here")} icon={Trophy}>
                <WinnerList winners={data.winners} />
              </Card>
            ) : (
              <Card title={t("Works for")} icon={Building2}>
                <BuyerList buyers={data.buyers} />
              </Card>
            )}
            <Card title={t("By year")} icon={CalendarRange}>
              <dl className="facts">
                {Object.entries(data.years).map(([year, value]) => (
                  <div key={year}>
                    <dt>{year}</dt>
                    <dd>{value ? formatMoney(t, value, "EUR") : t("No price")}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          </div>
          <Card title={t("Results")} icon={ScrollText}>
            <AwardList awards={data.awards} />
            {data.numbers.awards > data.awards.length && (
              <p className="hint">{t("The newest {0} are shown.", data.awards.length)}</p>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
