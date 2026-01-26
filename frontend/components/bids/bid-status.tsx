"use client";

import { useEffect, useRef } from "react";

import { useT } from "#i18n";
import { STATUS_NAMES, STATUSES } from "@/lib/bids";
import type { BidStatus } from "@/lib/types";

interface Props {
  value: BidStatus;
  label: string;
  busy: boolean;
  onChange: (status: BidStatus) => void;
}

// A changed bid moves to another column and is drawn again there. The focus follows it.
let moving = "";

/** Move a bid to another step, from "Interested" to "Won" or "Lost". */
export function BidStatusPicker({ value, label, busy, onChange }: Props) {
  const t = useT();
  const select = useRef<HTMLSelectElement>(null);
  useEffect(() => {
    if (moving !== label || busy) return;
    moving = "";
    if (document.activeElement === document.body) select.current?.focus();
  }, [busy, label, value]);
  return (
    <span className="status-picker">
      <select
        ref={select}
        aria-label={label}
        aria-busy={busy}
        value={value}
        disabled={busy}
        onChange={(event) => {
          moving = label;
          onChange(event.target.value as BidStatus);
        }}
      >
        {STATUSES.map((status) => (
          <option key={status} value={status}>
            {t(STATUS_NAMES[status])}
          </option>
        ))}
      </select>
      {busy && <span className="hint">{t("Saving…")}</span>}
    </span>
  );
}
