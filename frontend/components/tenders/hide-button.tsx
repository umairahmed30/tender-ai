"use client";

import { Eye, EyeOff } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { useT } from "#i18n";
import { announce } from "@/lib/announce";
import { call } from "@/lib/post";

interface Props {
  id: string;
  name: string;
  hidden: boolean;
  /** With words, on the page of the tender. */
  full?: boolean;
}

/** Leave a tender out of the lists, or bring it back. */
export function HideButton({ id, name, hidden, full = false }: Props) {
  const t = useT();
  const router = useRouter();
  const [busy, start] = useTransition();
  const [error, setError] = useState("");
  const Icon = hidden ? Eye : EyeOff;
  const text = hidden ? t("Show again") : t("Hide");

  async function set(hide: boolean) {
    await call(`/api/tenders/${encodeURIComponent(id)}/hidden`, { method: hide ? "PUT" : "DELETE" });
    router.refresh();
  }

  function change() {
    setError("");
    start(async () => {
      try {
        await set(!hidden);
        // The row is gone by now, so the way back is in the message.
        announce(hidden ? t("The tender shows again") : t("Tender hidden"), () => {
          set(hidden)
            .then(() => announce(t("Undone")))
            .catch((problem: Error) => announce(problem.message));
        });
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  return (
    <>
      <button
        type="button"
        className={full ? "button" : "icon-button hide-button"}
        aria-label={full ? undefined : `${text}: ${name}`}
        title={full ? undefined : text}
        disabled={busy}
        onClick={change}
      >
        <Icon aria-hidden="true" />
        {full && text}
      </button>
      {error && (
        <span className="error" role="alert">
          {error}
        </span>
      )}
    </>
  );
}
