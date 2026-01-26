import type { T } from "./i18n/translate";
import type { Fit } from "./types";

const WORDS: Record<string, string> = {
  shortlist: "Good fit",
  review: "Check fit",
  outside_region: "Outside your regions",
  ineligible: "Turnover too low",
};

/** The score helps to choose only among tenders that can fit. */
export const hasScore = (fit: Fit) => fit.decision === "shortlist" || fit.decision === "review";

/** Say how a tender fits the company, or "" when it is another line of work or closed. */
export function fitText(t: T, fit: Fit | null | undefined): string {
  const words = fit && WORDS[fit.decision];
  if (!words) return "";
  return hasScore(fit) ? `${t(words)}, ${fit.score}/100` : t(words);
}
