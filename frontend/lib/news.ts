import { countOf, formatDate } from "./format";
import type { T } from "./i18n/translate";
import type { Alert, Change } from "./types";

/** Say in one line what is unread, for example "3 new tenders (2 good fits), 1 deadline moved". */
export function describeNews(t: T, alerts: Alert[]): string {
  const unread = alerts.filter((alert) => !alert.seen);
  const having = (kind: Change["kind"]) =>
    unread.filter((alert) => alert.changes.some((change) => change.kind === kind));
  const [fresh, moved, documents] = [having("new").length, having("deadline").length, having("documents").length];
  const good = having("new").filter((alert) => alert.decision === "shortlist").length;
  const parts = [
    fresh && `${countOf(t, fresh, "new tender")} (${countOf(t, good, "good fit")})`,
    moved && (moved === 1 ? t("1 deadline moved") : t("{0} deadlines moved", moved)),
    documents && t("{0} got new documents", documents),
  ].filter(Boolean);
  return parts.length ? parts.join(", ") : t("Nothing unread");
}

/** Say one change of a tender in words. */
export function describeChange(t: T, { kind, before, after }: Change, decision: Alert["decision"]): string {
  if (kind === "new")
    return decision === "shortlist" ? t("New tender, good fit") : t("New tender, check if it fits you");
  if (kind === "documents") return t("New or changed buyer documents");
  return t("Deadline moved from {0} to {1}", formatDate(t, before), formatDate(t, after));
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
