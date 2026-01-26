import type { T } from "./i18n/translate";

/** A number with separators: 1234 as "1,234", or "1.234" in Italian. */
export function formatCount(t: T, value: number | null | undefined): string {
  return (value ?? 0).toLocaleString(t.lang === "en" ? "en-US" : t.locale, { useGrouping: "always" });
}

/** "1 tender", "2 tenders". Both forms stand in the Italian list, as "{0} tender" and "{0} tenders". */
export function countOf(t: T, number: number, name: string): string {
  return t(`{0} ${name}${number === 1 ? "" : "s"}`, formatCount(t, number));
}

/** An amount with its currency. Nothing or zero is shown as "Value not stated". */
export function formatMoney(t: T, value: number | null, currency: string | null, digits = 0): string {
  if (!value || value <= 0) return t("Value not stated");
  return new Intl.NumberFormat(t.lang === "en" ? "en-IE" : t.locale, {
    useGrouping: "always",
    style: "currency",
    currency: /^[A-Z]{3}$/.test(currency ?? "") ? currency! : "EUR",
    minimumFractionDigits: Number.isInteger(value) ? 0 : digits,
    maximumFractionDigits: digits,
  }).format(value);
}

/** Turn "2027-01-11 12:00" into "11 Jan 2027, 12:00". */
export function formatDate(t: T, value: string | null | undefined): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2}))?/.exec(value ?? "");
  if (!match) return value || t("Not recorded");
  const day = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  const text = day.toLocaleDateString(t.locale, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  return match[4] ? `${text}, ${match[4]}` : text;
}

/** "Wednesday, 30 December". */
export const longDay = (t: T, day: string) =>
  new Date(day.slice(0, 10)).toLocaleDateString(t.locale, {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  });

/** The Italian time now, as "YYYY-MM-DD HH:MM". Deadlines are in Italian time. */
export function romeNow(now = new Date()): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Rome", dateStyle: "short", timeStyle: "short" }).format(
    now,
  );
}

/** Whole days until a deadline, or -1 when it has passed. */
export function daysLeft(value: string | null, now = romeNow()): number | null {
  if (!value || !/^\d{4}-\d{2}-\d{2}/.test(value)) return null;
  const deadline = value.slice(0, 16).replace("T", " ");
  if (deadline < now.slice(0, deadline.length)) return -1;
  return Math.round((Date.parse(value.slice(0, 10)) - Date.parse(now.slice(0, 10))) / 86_400_000);
}

/** "Closes today", "1 day left", "Closed". */
export function leftText(t: T, days: number | null): string {
  if (days === null) return t("No date recorded");
  if (days < 0) return t("Closed");
  if (days === 0) return t("Closes today");
  return days === 1 ? t("1 day left") : t("{0} days left", days);
}

/** The date a number of days before today, where today counts as day one. */
export function daysAgo(days: number, now = romeNow()): string {
  return new Date(Date.parse(now.slice(0, 10)) - (days - 1) * 86_400_000).toISOString().slice(0, 10);
}

/** Added today or yesterday. */
export function isNew(addedAt: string | null, now = romeNow()): boolean {
  return Boolean(addedAt && addedAt >= daysAgo(2, now));
}

/** "3 documents", or that there is only the notice. */
export function documentCount(t: T, count: number): string {
  return count ? countOf(t, count, "document") : t("Notice only");
}

/** The notice says how long in Italian. */
export function showDuration(t: T, value: string): string {
  if (t.lang === "it") return value;
  const units: Record<string, string> = { giorni: "days", settimane: "weeks", mesi: "months", anni: "years" };
  return value.replace(/giorni|settimane|mesi|anni/, (unit) => units[unit] ?? unit);
}

/** The first and last day of a choice in the "Closes" filter, or null for an unknown one. */
export function closingDays(choice: string, now = romeNow()): [string, string] | null {
  const today = now.slice(0, 10);
  const ahead: Record<string, number> = { today: 0, week: 7, month: 30 };
  if (Object.hasOwn(ahead, choice)) return [today, daysAgo(1 - ahead[choice]!, now)];
  if (!/^\d{4}-\d{2}-\d{2}$/.test(choice)) return null;
  // Days such as 31 February do not exist.
  const date = new Date(choice);
  return !isNaN(date.getTime()) && date.toISOString().startsWith(choice) ? [choice, choice] : null;
}
