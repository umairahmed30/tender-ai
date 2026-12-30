"use client";

import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { useT } from "#i18n";
import { Problem } from "@/components/ui/problem";

interface Props {
  title: string;
  message: string;
  /** Where to go instead, for a page inside a tender. */
  back?: { href: string; name: string };
  /** What "Try again" does. By default the page is loaded again. */
  retry?: () => void;
}

/** A page that could not be loaded: why, and what to do now. */
export function LoadProblem({ title, message, back, retry }: Props) {
  const t = useT();
  const router = useRouter();
  const [busy, start] = useTransition();
  return (
    <Problem title={title}>
      <span role="alert">{message}</span>
      <span className="problem-actions">
        <button
          type="button"
          className="button primary"
          disabled={busy}
          onClick={() => start(() => (retry ? retry() : router.refresh()))}
        >
          <RefreshCw aria-hidden="true" data-spin={busy} />
          {busy ? t("Trying…") : t("Try again")}
        </button>
        {back && (
          <Link href={back.href} className="button">
            {back.name}
          </Link>
        )}
      </span>
    </Problem>
  );
}
