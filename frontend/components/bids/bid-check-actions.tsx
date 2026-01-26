"use client";

import { Check, Download, Plus, Undo2 } from "lucide-react";

import { useT } from "#i18n";
import { checkToCsv } from "@/lib/bid-check";
import type { BidCheck, BidNeed } from "@/lib/types";
import { useBid } from "@/lib/use-bid";

/** Put a line on the checklist, or tick it off there. */
export function NeedTask({ id, need }: { id: string; need: BidNeed }) {
  const t = useT();
  const { busy, error, addTasks, changeTask } = useBid(id);
  const task = need.task;
  if (!task) return null;
  const number = task.id;
  const title = t(need.title);
  const nothing = () => {};
  return (
    <span className="need-task">
      {number === null ? (
        <button
          type="button"
          className="link-button"
          disabled={busy}
          aria-label={t("Add to the checklist: {0}", title)}
          onClick={() => addTasks([{ key: task.key, title: need.title, detail: need.asks } as { title: string }])}
        >
          <Plus aria-hidden="true" />
          {t("Add to the checklist")}
        </button>
      ) : (
        <button
          type="button"
          className="link-button"
          disabled={busy}
          aria-label={task.done ? t("Not done yet: {0}", title) : t("Tick off: {0}", title)}
          onClick={() => changeTask(number, { done: !task.done }, nothing)}
        >
          {task.done ? <Undo2 aria-hidden="true" /> : <Check aria-hidden="true" />}
          {task.done ? t("Not done yet") : t("Tick off")}
        </button>
      )}
      {error && (
        <span className="error" role="alert">
          {error}
        </span>
      )}
    </span>
  );
}

/** Save the bid check as a CSV file. */
export function DownloadCheck({ id, check, now }: { id: string; check: BidCheck; now: string }) {
  const t = useT();
  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([checkToCsv(t, check, now)], { type: "text/csv;charset=utf-8" }));
    link.download = `bid-check-${id}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  return (
    <button type="button" className="button" onClick={download}>
      <Download aria-hidden="true" />
      {t("Download CSV")}
    </button>
  );
}
