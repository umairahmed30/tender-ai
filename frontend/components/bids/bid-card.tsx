"use client";

import { Bookmark } from "lucide-react";
import { useState } from "react";

import { BidChanges } from "@/components/bids/bid-changes";
import { BidStatusPicker } from "@/components/bids/bid-status";
import { Card } from "@/components/ui/card";
import type { TenderDetail } from "@/lib/types";
import { useBid } from "@/lib/use-bid";

/** Follow this tender: its status, your notes and changes to confirm. */
export function BidCard({ tender }: { tender: TenderDetail }) {
  const { bid } = tender;
  const { busy, error, save, confirm, remove } = useBid(tender.tender_id);
  const [draft, setDraft] = useState<string | null>(null);
  const notes = draft ?? bid?.notes ?? "";
  const edited = draft !== null && draft !== (bid?.notes ?? "");

  function stop() {
    if (notes && !window.confirm("Stop following this tender? Your notes will be deleted.")) return;
    setDraft(null);
    remove();
  }

  return (
    <Card title="Your bid" icon={Bookmark} className="bid-card">
      {bid ? (
        <>
          <BidChanges bid={bid} deadline={tender.deadline_at || tender.deadline} busy={busy} onConfirm={confirm} />
          <BidStatusPicker
            value={bid.status}
            label="Status of your bid"
            busy={busy}
            onChange={(status) => save({ status })}
          />
          <div>
            <label className="field-label" htmlFor="bid-notes">
              Notes
            </label>
            <textarea
              id="bid-notes"
              rows={4}
              maxLength={10000}
              placeholder="e.g. Ask Marco for the ISO certificate"
              value={notes}
              onChange={(event) => setDraft(event.target.value)}
            />
          </div>
          <div className="button-row">
            <button
              type="button"
              className="button"
              disabled={busy || !edited}
              onClick={() => save({ notes }, () => setDraft(null))}
            >
              {edited ? "Save notes" : "Saved"}
            </button>
            <button type="button" className="button danger" disabled={busy} onClick={stop}>
              Stop following
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="hint">Follow it to keep notes, and to be told when the deadline or the documents change.</p>
          <button type="button" className="button" disabled={busy} onClick={() => save({ status: "interested" })}>
            Follow this tender
          </button>
        </>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </Card>
  );
}
