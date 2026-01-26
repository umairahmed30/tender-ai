"use client";

import { History } from "lucide-react";
import { useState } from "react";

import { useT } from "#i18n";
import { Card } from "@/components/ui/card";
import { formatDate } from "@/lib/format";
import type { Activity } from "@/lib/types";

const FIRST = 5;
const ISO = /\d{4}-\d\d-\d\d(?: \d\d:\d\d)?/g;

/** Who did what on this tender. */
export function HistoryCard({ entries }: { entries: Activity[] }) {
  const t = useT();
  const [all, setAll] = useState(false);
  if (!entries.length) return null;
  return (
    <Card title={t("History")} icon={History} aside={<span className="hint">{t("Italian time")}</span>}>
      <ol className="activity">
        {entries.slice(0, all ? undefined : FIRST).map((entry, index) => (
          <li key={entries.length - index}>
            <strong>{t(entry.action)}</strong>
            {entry.detail && `: ${t(entry.detail).replace(ISO, (date) => formatDate(t, date))}`}
            <span className="hint">
              {entry.person && `${entry.person}, `}
              {formatDate(t, entry.at)}
            </span>
          </li>
        ))}
      </ol>
      {entries.length > FIRST && !all && (
        <button type="button" className="link-button" onClick={() => setAll(true)}>
          {t("Show all {0}", entries.length)}
        </button>
      )}
    </Card>
  );
}
