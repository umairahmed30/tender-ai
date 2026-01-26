"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { useT } from "#i18n";
import { Ledger } from "@/components/ui/ledger";
import { TenderRow } from "@/components/tenders/tender-row";
import { describeChange, describeNews, newestChange } from "@/lib/news";
import { post } from "@/lib/post";
import type { CompanyAlerts } from "@/lib/types";

const SHOWN = 10;

/** What the updates found for one saved company. */
export function CompanyNews({ company }: { company: CompanyAlerts }) {
  const t = useT();
  const router = useRouter();
  const [count, setCount] = useState(SHOWN);
  const [error, setError] = useState("");
  const [busy, start] = useTransition();
  const { alerts } = company;
  const unread = alerts.some((alert) => !alert.seen);

  function markRead() {
    setError("");
    start(async () => {
      try {
        await post(`/api/companies/${company.id}/seen`, { until: newestChange(alerts) });
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  return (
    <div className="company-news">
      <div className="news-head">
        <div>
          <h3>{company.name}</h3>
          <p className={unread ? undefined : "hint"}>
            {alerts.length ? describeNews(t, alerts) : t("Nothing new in this period")}
          </p>
        </div>
        {unread && (
          <button type="button" className="button" disabled={busy} onClick={markRead}>
            {t("Mark as read")}
          </button>
        )}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {alerts.length > 0 && (
        <Ledger>
          {alerts.slice(0, count).map((alert) => (
            <TenderRow
              key={alert.tender_id}
              id={alert.tender_id}
              title={alert.title}
              buyer={alert.buyer}
              deadline={alert.deadline}
              value={alert.estimated_value}
              currency={alert.currency}
              documents={alert.document_count}
              addedAt={null}
            >
              <ul className={alert.seen ? "news-changes read" : "news-changes"}>
                {[...new Set(alert.changes.map((change) => describeChange(t, change, alert.decision)))].map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            </TenderRow>
          ))}
        </Ledger>
      )}
      {alerts.length > count && (
        <button type="button" className="button" onClick={() => setCount(count + 20)}>
          {t("Show more ({0} left)", alerts.length - count)}
        </button>
      )}
    </div>
  );
}
