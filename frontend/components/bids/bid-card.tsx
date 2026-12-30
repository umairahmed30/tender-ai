"use client";

import { Bookmark } from "lucide-react";
import { useState } from "react";

import { useT } from "#i18n";
import { BidChanges } from "@/components/bids/bid-changes";
import { BidStatusPicker } from "@/components/bids/bid-status";
import { Card } from "@/components/ui/card";
import type { TenderDetail } from "@/lib/types";
import { useBid } from "@/lib/use-bid";

/** Follow this tender: its status, your notes and changes to confirm. */
export function BidCard({ tender }: { tender: TenderDetail }) {
  const t = useT();
  const { bid } = tender;
  const { busy, error, save, confirm, remove } = useBid(tender.tender_id);
  const [draft, setDraft] = useState<string | null>(null);
  const notes = draft ?? bid?.notes ?? "";
  const edited = draft !== null && draft !== (bid?.notes ?? "");

  function stop() {
    const tasks = tender.tasks.length > 0;
    const kept = notes && tasks ? "notes and checklist" : notes ? "notes" : tasks ? "checklist" : "";
    if (kept && !window.confirm(t(`Stop following this tender? Your ${kept} will be deleted.`))) return;
    setDraft(null);
    remove();
  }

  return (
    <Card title={t("Your bid")} icon={Bookmark} className="bid-card">
      {bid ? (
        <>
          <BidChanges bid={bid} deadline={tender.deadline_at || tender.deadline} busy={busy} onConfirm={confirm} />
          <BidStatusPicker
            value={bid.status}
            label={t("Status of your bid")}
            busy={busy}
            onChange={(status) => save({ status })}
          />
          <div>
            <label className="field-label" htmlFor="bid-notes">
              {t("Notes")}
            </label>
            <textarea
              id="bid-notes"
              rows={4}
              maxLength={10000}
              placeholder={t("e.g. Ask Marco for the ISO certificate")}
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
              {edited ? t("Save notes") : t("Saved")}
            </button>
            <button type="button" className="button danger" disabled={busy} onClick={stop}>
              {t("Stop following")}
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="hint">
            {t("Follow it to get a checklist, keep notes, and be told when the deadline or the documents change.")}
          </p>
          <button type="button" className="button" disabled={busy} onClick={() => save({ status: "interested" })}>
            {t("Follow this tender")}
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
