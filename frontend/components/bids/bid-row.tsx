"use client";

import { CalendarClock, ListTodo, TriangleAlert } from "lucide-react";

import { useT } from "#i18n";
import { BidChanges } from "@/components/bids/bid-changes";
import { BidStatusPicker } from "@/components/bids/bid-status";
import { TenderRow } from "@/components/tenders/tender-row";
import { TenderTile } from "@/components/tenders/tender-tile";
import { ProgressBar } from "@/components/ui/progress-bar";
import { isUrgent } from "@/lib/bids";
import { daysLeft, leftText } from "@/lib/format";
import { describeTasks, isLate } from "@/lib/tasks";
import type { BidItem } from "@/lib/types";
import { useBid } from "@/lib/use-bid";

/** One bid on the board. */
export function BidTile({ item }: { item: BidItem }) {
  return (
    <TenderTile tender={item}>
      <BidControls item={item} />
    </TenderTile>
  );
}

/** One bid in the list. */
export function BidRow({ item }: { item: BidItem }) {
  return (
    <TenderRow
      id={item.tender_id}
      title={item.title}
      buyer={item.buyer}
      deadline={item.deadline_at || item.deadline}
      value={item.estimated_value}
      currency={item.currency}
      documents={item.document_count}
      addedAt={null}
      kind={item.kind}
    >
      <BidControls item={item} />
    </TenderRow>
  );
}

function BidControls({ item }: { item: BidItem }) {
  const t = useT();
  const { busy, error, save, confirm } = useBid(item.tender_id);
  const deadline = item.deadline_at || item.deadline;
  return (
    <div className="bid-row">
      <BidChanges bid={item.bid} deadline={deadline} busy={busy} onConfirm={confirm} />
      {isUrgent(item) && (
        <p className="fact-state" data-late="true">
          <CalendarClock aria-hidden="true" />
          {t("Deadline soon: {0}", leftText(t, daysLeft(deadline)).toLowerCase())}
        </p>
      )}
      {item.progress.conflicts > 0 && (
        <p className="fact-state" data-conflict="true">
          <TriangleAlert aria-hidden="true" />
          {t("The documents and the notice do not agree")}
        </p>
      )}
      {item.tasks && (
        <p className="fact-state" data-late={isLate({ due: item.tasks.next_due, done_at: null })}>
          <ListTodo aria-hidden="true" />
          {describeTasks(t, item.tasks)}
        </p>
      )}
      {item.progress.total > 0 && <ProgressBar progress={item.progress} />}
      {item.bid.notes && <p className="bid-notes">{item.bid.notes}</p>}
      <BidStatusPicker
        value={item.bid.status}
        label={t("Status of your bid for {0}", item.tender_id)}
        busy={busy}
        onChange={(status) => save({ status })}
      />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
