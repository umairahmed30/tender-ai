import { formatDate } from "./format";
import type { Alert, Change } from "./types";

/** Say in one line what is unread, for example "3 new tenders (2 good fits), 1 deadline moved". */
export function describeNews(alerts: Alert[]): string {
  const unread = alerts.filter((alert) => !alert.seen);
  const having = (kind: Change["kind"]) =>
    unread.filter((alert) => alert.changes.some((change) => change.kind === kind));
  const [fresh, moved, documents] = [having("new").length, having("deadline").length, having("documents").length];
  const good = having("new").filter((alert) => alert.decision === "shortlist").length;
  const parts = [
    fresh && `${fresh} new ${fresh === 1 ? "tender" : "tenders"} (${good} good ${good === 1 ? "fit" : "fits"})`,
    moved && `${moved} ${moved === 1 ? "deadline" : "deadlines"} moved`,
    documents && `${documents} got new documents`,
  ].filter(Boolean);
  return parts.length ? parts.join(", ") : "Nothing unread";
}

export function describeChange({ kind, before, after }: Change, decision: Alert["decision"]): string {
  if (kind === "new") return decision === "shortlist" ? "New tender, good fit" : "New tender, check if it fits you";
  if (kind === "documents") return "New or changed buyer documents";
  return `Deadline moved from ${formatDate(before)} to ${formatDate(after)}`;
}

/** The newest change on the page. Marking as read must not hide what an update adds later. */
export function newestChange(alerts: Alert[]): string {
  return (
    alerts
      .flatMap((alert) => alert.changes.map((change) => change.found_at))
      .sort()
      .at(-1) ?? ""
  );
}
