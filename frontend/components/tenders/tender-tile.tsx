import { Banknote, Building2, CalendarClock, Files, type LucideIcon, MapPin } from "lucide-react";
import Link from "next/link";

import { NoticeId } from "@/components/tenders/notice-id";
import { STATUS_NAMES } from "@/lib/bids";
import { daysLeft, documentCount, formatDate, formatMoney, isNew } from "@/lib/format";
import { regionNames, splitTitle, tidyName } from "@/lib/titles";
import type { TenderSummary } from "@/lib/types";

/** One tender as a card, for the board and the card view. */
export function TenderTile({ tender, children }: { tender: TenderSummary; children?: React.ReactNode }) {
  const { category, name } = splitTitle(tender.title, tender.buyer);
  const deadline = tender.deadline_at || tender.deadline;
  const days = daysLeft(deadline);
  const region = regionNames(tender.place_of_performance);
  return (
    <article className="panel tile">
      <h3 title={tender.title ?? undefined}>
        <Link href={`/tenders/${encodeURIComponent(tender.tender_id)}`} prefetch={false} lang="it">
          {name}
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
          name="Deadline"
          state={days === null ? "unknown" : days < 0 ? "closed" : days <= 7 ? "soon" : "open"}
        >
          {formatDate(deadline)}
          {days !== null && (
            <span>{days < 0 ? "Closed" : days === 0 ? "Today" : days === 1 ? "1 day left" : `${days} days left`}</span>
          )}
        </Fact>
        <Fact icon={Banknote} name="Value" state={tender.estimated_value ? "strong" : "unknown"}>
          {formatMoney(tender.estimated_value, tender.currency)}
        </Fact>
        <Fact icon={Building2} name="Buyer">
          {tidyName(tender.buyer ?? "") || "Not recorded"}
        </Fact>
        {region && (
          <Fact icon={MapPin} name="Region">
            {region}
          </Fact>
        )}
        <Fact icon={Files} name="Documents" state={tender.document_count ? undefined : "unknown"}>
          {documentCount(tender.document_count)}
        </Fact>
      </dl>
      {children}
      <footer className="tile-foot">
        <NoticeId id={tender.tender_id} />
        {!children && (
          <span>
            {isNew(tender.added_at) && <span className="tag new">New</span>}
            {tender.bid_status && (
              <span className={`tag bid-${tender.bid_status}`}>{STATUS_NAMES[tender.bid_status]}</span>
            )}
            {tender.deadline_changes > 0 && <span className="tag moved">Deadline moved</span>}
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
