export function formatCount(value: number | null | undefined): string {
  return (value ?? 0).toLocaleString("en-US");
}

export function formatMoney(value: number | null, currency: string | null, digits = 0): string {
  if (!value || value <= 0) return "Value not stated";
  return new Intl.NumberFormat("en-IE", {
    style: "currency",
    currency: /^[A-Z]{3}$/.test(currency ?? "") ? currency! : "EUR",
    minimumFractionDigits: Number.isInteger(value) ? 0 : digits,
    maximumFractionDigits: digits,
  }).format(value);
}

/** Turn "2027-01-11 12:00" into "11 Jan 2027, 12:00". */
export function formatDate(value: string | null | undefined): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2}))?/.exec(value ?? "");
  if (!match) return value || "Not recorded";
  const day = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  const text = day.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  return match[4] ? `${text}, ${match[4]}` : text;
}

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

/** The date a number of days before today, where today counts as day one. */
export function daysAgo(days: number, now = romeNow()): string {
  return new Date(Date.parse(now.slice(0, 10)) - (days - 1) * 86_400_000).toISOString().slice(0, 10);
}

/** Added today or yesterday. */
export function isNew(addedAt: string | null, now = romeNow()): boolean {
  return Boolean(addedAt && addedAt >= daysAgo(2, now));
}

export function documentCount(count: number): string {
  if (!count) return "Notice only";
  return `${count} ${count === 1 ? "document" : "documents"}`;
}

export function englishDuration(value: string): string {
  const units: Record<string, string> = { giorni: "days", settimane: "weeks", mesi: "months", anni: "years" };
  return value.replace(/giorni|settimane|mesi|anni/, (unit) => units[unit] ?? unit);
}
