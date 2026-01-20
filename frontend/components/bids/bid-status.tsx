"use client";

import { STATUS_NAMES, STATUSES } from "@/lib/bids";
import type { BidStatus } from "@/lib/types";

interface Props {
  value: BidStatus;
  label: string;
  busy: boolean;
  onChange: (status: BidStatus) => void;
}

export function BidStatusPicker({ value, label, busy, onChange }: Props) {
  return (
    <select
      aria-label={label}
      value={value}
      disabled={busy}
      onChange={(event) => onChange(event.target.value as BidStatus)}
    >
      {STATUSES.map((status) => (
        <option key={status} value={status}>
          {STATUS_NAMES[status]}
        </option>
      ))}
    </select>
  );
}
