import { Banknote, Building2, CalendarClock, Files, type LucideIcon, MapPin } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { FitTag } from "@/components/tenders/fit-tag";
import { KindTag } from "@/components/tenders/kind-tag";
import { MovedTag } from "@/components/tenders/moved-tag";
import { NoticeId } from "@/components/tenders/notice-id";
import { LinkPending } from "@/components/ui/link-pending";
import { STATUS_NAMES } from "@/lib/bids";
import { daysLeft, documentCount, formatDate, formatMoney, isNew } from "@/lib/format";
import { regionNames, splitTitle, tidyName } from "@/lib/titles";
import type { TenderSummary } from "@/lib/types";

/** One tender as a card, for the board and the card view. */
export function TenderTile({
  tender,
  marks,
  action,
  children,
}: {
  tender: TenderSummary;
  marks?: React.ReactNode;
  action?: React.ReactNode;
  children?: React.ReactNode;
}) {
  const t = useT();
  const { category, name } = splitTitle(tender.title, tender.buyer);
  const deadline = tender.deadline_at || tender.deadline;
  const days = daysLeft(deadline);
  const region = regionNames(t, tender.place_of_performance);
  return (
    <article className="panel tile">
      <p className="quiet">
        <KindTag kind={tender.kind} />
        {isNew(tender.added_at) && <span>{t("New")}</span>}
        {action}
      </p>
      <h3 title={tender.title ?? undefined}>
        <Link href={`/tenders/${encodeURIComponent(tender.tender_id)}`} prefetch={false} lang="it">
          {name}
          <LinkPending />
        </Link>
      </h3>
      {category && (
        <p className="tile-kind" lang="it">
          {category}
        </p>
      )}
      <dl className="tile-facts">
        <Fact
          icon={CalendarClock}
          name={t("Deadline")}
          state={days === null ? "unknown" : days < 0 ? "closed" : days <= 7 ? "soon" : "open"}
        >
          {formatDate(t, deadline)}
          {days !== null && (
            <span>
              {days < 0
                ? t("Closed")
                : days === 0
                  ? t("Today")
                  : days === 1
                    ? t("1 day left")
                    : t("{0} days left", days)}
            </span>
          )}
        </Fact>
        <Fact icon={Banknote} name={t("Value")} state={tender.estimated_value ? "strong" : "unknown"}>
          {formatMoney(t, tender.estimated_value, tender.currency)}
        </Fact>
        <Fact icon={Building2} name={t("Buyer")}>
          {tidyName(tender.buyer ?? "") || t("Not recorded")}
        </Fact>
        {region && (
          <Fact icon={MapPin} name={t("Region")}>
            {region}
          </Fact>
        )}
        <Fact icon={Files} name={t("Documents")} state={tender.document_count ? undefined : "unknown"}>
          {documentCount(t, tender.document_count)}
        </Fact>
      </dl>
      {children}
      <footer className="tile-foot">
        <NoticeId id={tender.tender_id} />
        {!children && (
          <span>
            <FitTag fit={tender.fit} />
            {tender.bid_status && (
              <span className={`tag bid-${tender.bid_status}`}>{t(STATUS_NAMES[tender.bid_status])}</span>
            )}
            {tender.deadline_changes > 0 && <MovedTag />}
            {marks}
          </span>
        )}
      </footer>
    </article>
  );
}

function Fact({
  icon: Icon,
  name,
  state,
  children,
}: {
  icon: LucideIcon;
  name: string;
  state?: string;
  children: React.ReactNode;
}) {
  return (
    <div data-state={state}>
      <dt>
        <Icon aria-hidden="true" />
        <span className="sr-only">{name}</span>
      </dt>
      <dd>{children}</dd>
    </div>
  );
}
