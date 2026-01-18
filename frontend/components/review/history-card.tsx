"use client";

import { History } from "lucide-react";
import { useState } from "react";

import { Card } from "@/components/ui/card";
import { formatDate } from "@/lib/format";
import type { Activity } from "@/lib/types";

const FIRST = 5;
const ISO = /\d{4}-\d\d-\d\d(?: \d\d:\d\d)?/g;

/** Who did what on this tender. */
export function HistoryCard({ entries }: { entries: Activity[] }) {
  const [all, setAll] = useState(false);
  if (!entries.length) return null;
  return (
    <Card title="History" icon={History} aside={<span className="hint">Italian time</span>}>
      <ol className="activity">
        {entries.slice(0, all ? undefined : FIRST).map((entry, index) => (
          <li key={entries.length - index}>
            <strong>{entry.action}</strong>
            {entry.detail && `: ${entry.detail.replace(ISO, (date) => formatDate(date))}`}
            <span className="hint">
              {entry.person && `${entry.person}, `}
              {formatDate(entry.at)}
            </span>
          </li>
        ))}
      </ol>
      {entries.length > FIRST && !all && (
        <button type="button" className="link-button" onClick={() => setAll(true)}>
          Show all {entries.length}
        </button>
      )}
    </Card>
  );
}
