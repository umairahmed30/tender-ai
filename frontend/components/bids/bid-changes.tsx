import { useT } from "#i18n";
import { bidChanges } from "@/lib/bids";
import type { Bid } from "@/lib/types";

interface Props {
  bid: Bid;
  deadline: string | null;
  busy: boolean;
  onConfirm: () => void;
}

/** What changed on a bid since the person last confirmed it. */
export function BidChanges({ bid, deadline, busy, onConfirm }: Props) {
  const t = useT();
  const changes = bidChanges(t, bid, deadline);
  if (!changes.length) return null;
  return (
    <div className="bid-changes" role="status">
      <ul>
        {changes.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
      <button type="button" className="button" disabled={busy} onClick={onConfirm}>
        {t("Got it")}
      </button>
    </div>
  );
}
