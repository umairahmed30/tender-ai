import { ExternalLink } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { formatDate, formatMoney } from "@/lib/format";
import { describeCovered, winnerNames } from "@/lib/market";
import { SOURCES } from "@/lib/source";
import { tidyName, tidyTitle } from "@/lib/titles";
import type { Award, MarketOverview } from "@/lib/types";

const euros = (t: ReturnType<typeof useT>, value: number | null) => formatMoney(t, value, "EUR");

/** Results, each with its public notice. */
export function AwardList({ awards, ending = false }: { awards: Award[]; ending?: boolean }) {
  const t = useT();
  return (
    <ul className="award-list">
      {awards.map((award, index) => (
        <li key={`${award.notice}-${award.cig}-${index}`}>
          <div>
            <strong lang="it">{tidyTitle(award.title, award.buyer)}</strong>
            <span className="hint">
              {tidyName(award.buyer)}
              {award.region && `, ${award.region}`}
            </span>
            <span>
              {award.winners.length === 1 ? t("Winner:") : t("Winners:")} {winnerNames(t, award)}
            </span>
          </div>
          <div className="award-numbers">
            {ending && award.ends && (
              <span>
                <strong>{t("Ends {0}", formatDate(t, award.ends))}</strong>{" "}
                {award.ends_from === "calculated" && (
                  <span className="hint">{t("calculated from the signing and the duration, without extensions")}</span>
                )}
              </span>
            )}
            <span>
              <strong>{euros(t, award.price)}</strong>{" "}
              {award.framework && <span className="tag">{t("framework")}</span>}
            </span>
            {award.discount !== null && (
              <span className="hint">
                {t("{0}% below the estimate of {1}", award.discount, euros(t, award.estimated))}
              </span>
            )}
            {award.offers !== null && <span className="hint">{t("Offers: {0}", award.offers)}</span>}
            <a href={award.url} target="_blank" rel="noopener noreferrer" className="cite">
              <ExternalLink aria-hidden="true" />
              {SOURCES[award.source]} {award.cig || award.notice.slice(0, 11)}, {formatDate(t, award.published)}
            </a>
          </div>
        </li>
      ))}
    </ul>
  );
}

/** The figures above a list, and always what they were counted from. */
export function MarketNumbers({ data }: { data: MarketOverview }) {
  const t = useT();
  const { numbers } = data;
  return (
    <>
      <ul className="market-numbers">
        <li>
          <strong>{numbers.awards.toLocaleString(t.locale)}</strong> {t("results")}
        </li>
        <li>
          <strong>{numbers.value ? euros(t, numbers.value) : "–"}</strong> {t("together")}
          {numbers.without_price > 0 && (
            <span className="hint"> {t("{0} without a price", numbers.without_price)}</span>
          )}
        </li>
        <li>
          <strong>{numbers.discount === null ? "–" : `${numbers.discount.toLocaleString(t.locale)}%`}</strong>{" "}
          {t("below the estimate (median)")}
          <span className="hint"> {t("from {0} results", numbers.discounts)}</span>
        </li>
      </ul>
      <p className="hint">
        {t(
          "Counted from the saved public notices, not the whole market. Direct awards below the limit are left out, and an estimate can include options.",
        )}{" "}
        {describeCovered(t, data.covered)}
      </p>
    </>
  );
}

/** Winners, the most successful first. Each name opens its results. */
export function WinnerList({ winners, query = "" }: { winners: MarketOverview["winners"]; query?: string }) {
  const t = useT();
  return (
    <ol className="rank-list">
      {winners.map((winner) => (
        <li key={winner.key}>
          <Link href={`/market/awards?winner=${encodeURIComponent(winner.key)}${query}`} prefetch={false}>
            {tidyName(winner.name)}
          </Link>
          <span>
            <strong>{winner.wins}</strong> {t("won")}
          </span>
          <span className="hint">
            {winner.value ? euros(t, winner.value) : t("No price")}
            {winner.wins > winner.alone && `, ${t("{0} in a group", winner.wins - winner.alone)}`}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** Buyers, the biggest spender first. Each name opens its results. */
export function BuyerList({ buyers, query = "" }: { buyers: MarketOverview["buyers"]; query?: string }) {
  const t = useT();
  return (
    <ol className="rank-list">
      {buyers.map((buyer) => (
        <li key={buyer.key}>
          <Link href={`/market/awards?buyer=${encodeURIComponent(buyer.name)}${query}`} prefetch={false}>
            {tidyName(buyer.name)}
          </Link>
          <span>
            <strong>{buyer.awards}</strong> {t("results")}
          </span>
          <span className="hint">{buyer.value ? euros(t, buyer.value) : t("No price")}</span>
        </li>
      ))}
    </ol>
  );
}
