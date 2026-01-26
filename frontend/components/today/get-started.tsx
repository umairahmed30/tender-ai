import { Check, ChevronRight, Clock, LoaderCircle } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { UpdateProgress } from "@/components/ui/update-progress";
import { firstSteps, type Step } from "@/lib/freshness";
import type { Updates } from "@/lib/types";

const WORDS: Record<Step["state"], string> = {
  done: "Done",
  running: "Running now",
  open: "To do",
  later: "Later",
};

function Mark({ state, number }: { state: Step["state"]; number: number }) {
  if (state === "done") return <Check aria-hidden="true" />;
  if (state === "running") return <LoaderCircle aria-hidden="true" data-spin="true" />;
  if (state === "later") return <Clock aria-hidden="true" />;
  return <>{number}</>;
}

/** Shown on the home page until the first tenders are saved. */
export function GetStarted({ company, updates }: { company: string | null; updates: Updates | null }) {
  const t = useT();
  const running = Boolean(updates?.running);
  return (
    <section className="panel get-started">
      <h2>{t("Get started")}</h2>
      <p className="muted">{t("No tenders are saved yet. Three steps fill this page.")}</p>
      <ol>
        {firstSteps(t, company, running).map(({ title, about, href, action, state }, index) => (
          <li key={title} data-state={state}>
            <span className="step-mark">
              <Mark state={state} number={index + 1} />
            </span>
            <div>
              <h3>
                {title} <span className="step-state">{t(WORDS[state])}</span>
              </h3>
              <p>{about}</p>
              {state === "running" && <UpdateProgress progress={updates?.progress ?? null} />}
            </div>
            <Link href={href} className={state === "open" ? "button primary" : "button"}>
              {action}
              <ChevronRight aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
