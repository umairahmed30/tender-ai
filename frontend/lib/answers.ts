import type { T } from "./i18n/translate";
import { fileName } from "./quote";
import type { Answer } from "./types";

export interface Asked {
  id: number;
  question: string;
  answer: Answer;
}

// Kept while the app stays open in this tab, and nowhere else: a new load of the page starts empty.
const kept = new Map<string, Asked[]>();
const MOST = 20;

/** The answers of this visit for one tender, newest first. */
export const answersOf = (tenderId: string): Asked[] => kept.get(tenderId) ?? [];

/** Add an answer in front of the earlier ones. */
export function keepAnswer(tenderId: string, question: string, answer: Answer): Asked[] {
  const before = answersOf(tenderId);
  const next = [{ id: (before[0]?.id ?? 0) + 1, question, answer }, ...before].slice(0, MOST);
  kept.set(tenderId, next);
  return next;
}

/** An answer as plain text. Its sources always go with it, and so does the doubt. */
export function answerText(t: T, { question, answer }: Asked, nameOf: (source: string) => string): string {
  const sources = answer.citations.map(
    ({ source, page, excerpt }) =>
      `- ${nameOf(source)} (${fileName(source)}), ${t("p. {0}", page)}: “${excerpt.trim()}”`,
  );
  return [
    question,
    `${answer.low_confidence ? t("Not sure: ") : ""}${t(answer.answer)}`,
    sources.length ? `${t("Sources:")}\n${sources.join("\n")}` : t("No source was found."),
  ].join("\n\n");
}
