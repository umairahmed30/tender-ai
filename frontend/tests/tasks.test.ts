import { expect, it } from "vitest";

import { describeAlerts, describeTasks, fromDocuments, isLate } from "@/lib/tasks";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

it("says how far a checklist is", () => {
  expect(describeTasks(en, { total: 8, done: 3, next_due: "2027-01-05" })).toBe(
    "3 of 8 tasks done, next by 5 Jan 2027",
  );
  expect(describeTasks(en, { total: 1, done: 0, next_due: null })).toBe("0 of 1 task done");
  expect(describeTasks(en, { total: 8, done: 8, next_due: null })).toBe("All 8 tasks done");
  expect(describeTasks(en, { total: 1, done: 1, next_due: null })).toBe("The task is done");
});

it("marks open tasks as late from the day after their date", () => {
  const now = "2026-12-30 14:00";
  expect(isLate({ due: "2026-12-29", done_at: null }, now)).toBe(true);
  expect(isLate({ due: "2026-12-30", done_at: null }, now)).toBe(false);
  expect(isLate({ due: "2026-12-29", done_at: "2026-12-30 09:00" }, now)).toBe(false);
  expect(isLate({ due: null, done_at: null }, now)).toBe(false);
});

it("leads only from requirements to a page", () => {
  expect(["", "step:dgue", "a1b2"].map(fromDocuments)).toEqual([false, false, true]);
});

it("counts the tasks that need attention", () => {
  const alerts = (["late", "late", "soon", null] as const).map((alert) => ({ alert }));
  expect(describeAlerts(en, alerts)).toBe("2 tasks late, 1 task due within 3 days");
  expect(describeAlerts(en, [{ alert: null }])).toBe("");
  expect(describeAlerts(en, [{ alert: "after_deadline" }])).toBe("1 task planned after the deadline");
});
