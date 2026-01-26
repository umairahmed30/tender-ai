"use client";

import { AlarmClock } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { useT } from "#i18n";
import { leftText } from "@/lib/format";
import { call } from "@/lib/post";
import { describeTasks } from "@/lib/tasks";
import { splitTitle } from "@/lib/titles";
import type { Reminder } from "@/lib/types";

/** Bids whose deadline is 7, 3 or 1 days away. Each reminder comes once, until it is put away. */
export function Reminders({ reminders }: { reminders: Reminder[] }) {
  const t = useT();
  const router = useRouter();
  const [busy, start] = useTransition();
  const [error, setError] = useState("");
  if (!reminders.length) return null;

  function putAway(id: string) {
    setError("");
    start(async () => {
      try {
        await call(`/api/reminders/${encodeURIComponent(id)}`, { method: "DELETE" });
        start(() => router.refresh());
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  return (
    <section className="panel reminders" aria-label={t("Reminders")}>
      <ul>
        {reminders.map((item) => (
          <li key={item.tender_id} data-near={item.stage < 7}>
            <AlarmClock aria-hidden="true" />
            <div>
              <strong>
                {leftText(t, item.days)}
                {/\d\d:\d\d/.test(item.deadline) && t(" at {0}, Italian time", item.deadline.slice(11, 16))}
              </strong>
              <Link href={`/tenders/${encodeURIComponent(item.tender_id)}`} prefetch={false} lang="it">
                {splitTitle(item.title, item.buyer).name}
              </Link>
              <span className="hint">{item.tasks ? describeTasks(t, item.tasks) : t("No checklist yet")}</span>
            </div>
            <button type="button" className="button" disabled={busy} onClick={() => putAway(item.tender_id)}>
              {t("Got it")}
            </button>
          </li>
        ))}
      </ul>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
