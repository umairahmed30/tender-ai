"use client";

import { TriangleAlert } from "lucide-react";

import { BidChanges } from "@/components/bids/bid-changes";
import { BidStatusPicker } from "@/components/bids/bid-status";
import { TenderRow } from "@/components/tenders/tender-row";
import { TenderTile } from "@/components/tenders/tender-tile";
import { ProgressBar } from "@/components/ui/progress-bar";
import type { BidItem } from "@/lib/types";
import { useBid } from "@/lib/use-bid";

export function BidTile({ item }: { item: BidItem }) {
  return (
    <TenderTile tender={item}>
      <BidControls item={item} />
    </TenderTile>
  );
}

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
    >
      <BidControls item={item} />
    </TenderRow>
  );
}

function BidControls({ item }: { item: BidItem }) {
  const { busy, error, save, confirm } = useBid(item.tender_id);
  const deadline = item.deadline_at || item.deadline;
  return (
    <div className="bid-row">
      <BidChanges bid={item.bid} deadline={deadline} busy={busy} onConfirm={confirm} />
      {item.progress.conflicts > 0 && (
        <p className="fact-state" data-conflict="true">
          <TriangleAlert aria-hidden="true" />
          The documents and the notice do not agree
        </p>
      )}
      {item.progress.total > 0 && <ProgressBar progress={item.progress} />}
      {item.bid.notes && <p className="bid-notes">{item.bid.notes}</p>}
      <BidStatusPicker
        value={item.bid.status}
        label={`Status of your bid for ${item.tender_id}`}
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
