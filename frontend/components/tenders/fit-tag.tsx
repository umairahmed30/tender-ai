import { useT } from "#i18n";
import { fitText, hasScore } from "@/lib/fit";
import type { Fit } from "@/lib/types";

/** How well a tender fits the company, as a ring and a word. */
export function FitTag({ fit }: { fit?: Fit | null }) {
  const t = useT();
  const text = fitText(t, fit);
  if (!fit || !text) return null;
  return (
    <span className={`tag fit-${fit.decision}`}>
      {hasScore(fit) && (
        <svg className="ring" viewBox="0 0 20 20" aria-hidden="true">
          <circle cx="10" cy="10" r="7.5" />
          <circle cx="10" cy="10" r="7.5" pathLength="100" strokeDasharray={`${fit.score} 100`} />
        </svg>
      )}
      {text}
    </span>
  );
}
