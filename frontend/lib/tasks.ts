import { countOf, formatDate, romeNow } from "./format";
import type { T } from "./i18n/translate";
import type { BidItem, OpenTask, Task, TaskStatus } from "./types";

/** The steps of a task. "done" is the same as a ticked box. */
export const TASK_STATUS: Record<TaskStatus, string> = {
  todo: "To do",
  doing: "Working on it",
  waiting: "Waiting for others",
  done: "Finished",
};

/** Why a task needs attention. */
export const TASK_ALERTS: Record<NonNullable<OpenTask["alert"]>, string> = {
  late: "Late",
  soon: "Due soon",
  after_deadline: "Planned after the deadline",
};

/** A task that a person wrote stays as it is. The others are texts of the app. */
export const taskTitle = (t: T, { key, title }: { key: string; title: string }) => (key ? t(title) : title);

/** Tasks made from a rule in the documents lead to its page. Usual steps and own tasks do not. */
export const fromDocuments = (key: string) => key !== "" && !/^(step|doc):/.test(key);

/** Say if the day of an open task has passed. */
export function isLate({ due, done_at }: Pick<Task, "due" | "done_at">, now = romeNow()): boolean {
  return Boolean(due && !done_at && due < now.slice(0, 10));
}

/** "3 of 8 tasks done, next by 5 Jan 2027". */
export function describeTasks(t: T, tasks: NonNullable<BidItem["tasks"]>): string {
  if (tasks.done === tasks.total)
    return tasks.total === 1 ? t("The task is done") : t("All {0} done", countOf(t, tasks.total, "task"));
  const next = tasks.next_due ? t(", next by {0}", formatDate(t, tasks.next_due)) : "";
  return t("{0} of {1} done", tasks.done, countOf(t, tasks.total, "task")) + next;
}

/** "2 tasks late, 1 task due soon", or "" when nothing needs attention. */
export function describeAlerts(t: T, tasks: Pick<OpenTask, "alert">[]): string {
  const count = (alert: OpenTask["alert"]) => tasks.filter((task) => task.alert === alert).length;
  return [
    count("late") && t("{0} late", countOf(t, count("late"), "task")),
    count("soon") && t("{0} due within 3 days", countOf(t, count("soon"), "task")),
    count("after_deadline") && t("{0} planned after the deadline", countOf(t, count("after_deadline"), "task")),
  ]
    .filter(Boolean)
    .join(", ");
}
