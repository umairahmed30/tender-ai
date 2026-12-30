"use client";

import { RefreshCw, Square } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { useT } from "#i18n";
import { post } from "@/lib/post";
import { usePolling } from "@/lib/use-polling";

/** Start an update, or stop the one that is running. What it finished is kept. */
export function UpdateButton({ running }: { running: boolean }) {
  const t = useT();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, start] = useTransition();
  usePolling(running, 5);

  function send(action: "run" | "stop") {
    setError("");
    start(async () => {
      try {
        await post(`/api/updates/${action}`, {});
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  return (
    <div className="update-action">
      {running ? (
        <button type="button" className="button" disabled={busy} onClick={() => send("stop")}>
          <Square aria-hidden="true" />
          {busy ? t("Stopping…") : t("Stop the update")}
        </button>
      ) : (
        <button type="button" className="button primary" disabled={busy} onClick={() => send("run")}>
          <RefreshCw aria-hidden="true" data-spin={busy} />
          {busy ? t("Starting…") : t("Update now")}
        </button>
      )}
      <p className={error ? "error" : "hint"} role="status">
        {error ||
          (running
            ? t("This can take up to an hour. You can leave this page, or stop it: finished work is kept.")
            : "")}
      </p>
    </div>
  );
}
