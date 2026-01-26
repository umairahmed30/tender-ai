import { expect, it } from "vitest";

import { answersOf, answerText, keepAnswer } from "@/lib/answers";
import type { Answer } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const answer = (change: Partial<Answer> = {}) =>
  ({
    answer: "Yes, a visit is required.",
    low_confidence: false,
    citations: [{ source: "docs/1/a.pdf", page: 4, excerpt: " il sopralluogo è obbligatorio " }],
    ...change,
  }) as Answer;

it("keeps earlier answers of the same tender, newest first", () => {
  expect(answersOf("1")).toEqual([]);
  keepAnswer("1", "First?", answer());
  keepAnswer("1", "Second?", answer());
  keepAnswer("2", "Other?", answer());
  expect(answersOf("1").map((item) => item.question)).toEqual(["Second?", "First?"]);
  expect(new Set(answersOf("1").map((item) => item.id)).size).toBe(2);
  for (let count = 0; count < 30; count++) keepAnswer("1", "More?", answer());
  expect(answersOf("1")).toHaveLength(20);
});

it("copies an answer with its sources and its doubt", () => {
  const text = answerText(
    en,
    { id: 1, question: "Is a visit required?", answer: answer({ low_confidence: true }) },
    () => "Rules",
  );
  expect(text).toBe(
    "Is a visit required?\n\nNot sure: Yes, a visit is required.\n\nSources:\n- Rules (a.pdf), p. 4: “il sopralluogo è obbligatorio”",
  );
  expect(answerText(en, { id: 1, question: "Q", answer: answer({ citations: [] }) }, String)).toContain(
    "No source was found.",
  );
});
