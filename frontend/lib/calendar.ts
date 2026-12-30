import { isOpenConflict } from "./checks";
import { formatDate } from "./format";
import type { T } from "./i18n/translate";
import { splitTitle, tidyName } from "./titles";
import type { TenderDetail } from "./types";

const stamp = (date: Date) => date.toISOString().replace(/[-:]|\.\d+/g, "");

/** An Italian date and time as a moment in world time, with summer time taken into account. */
export function romeToUtc(text: string): Date {
  const wanted = Date.parse(`${text.slice(0, 16).replace(" ", "T")}Z`);
  const shown = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Rome", dateStyle: "short", timeStyle: "short" });
  const ahead = (moment: number) => Date.parse(`${shown.format(moment).replace(" ", "T")}Z`) - moment;
  return new Date(wanted - ahead(wanted - ahead(wanted)));
}

const escape = (text: string) => text.replace(/[\\;,]/g, "\\$&").replace(/\r?\n/g, "\\n");

/** Lines in a calendar file hold up to 75 bytes. Longer ones go on after a space. */
function fold(line: string): string {
  const parts: string[] = [];
  let part = "";
  let size = 0;
  for (const letter of line) {
    const bytes = new TextEncoder().encode(letter).length;
    if (size + bytes > 73) {
      parts.push(part);
      part = "";
      size = 0;
    }
    part += letter;
    size += bytes;
  }
  return [...parts, part].join("\r\n ");
}

/** The deadline to work to: the earlier one while the documents and the notice disagree. */
export function workingDeadline(tender: Pick<TenderDetail, "deadline_at" | "deadline" | "facts">) {
  const official = tender.deadline_at || tender.deadline;
  const other = tender.facts.find((fact) => fact.kind === "deadline" && isOpenConflict(fact))?.detail;
  if (!official || !other || !/^\d{4}-\d{2}-\d{2}/.test(other)) return { deadline: official, other: null };
  return other < official ? { deadline: other, other: official } : { deadline: official, other };
}

/** The deadline as a calendar file with two reminders, or null when there is no date. */
export function calendarFile(t: T, tender: TenderDetail, now = new Date()): string | null {
  const { deadline, other } = workingDeadline(tender);
  if (!deadline) return null;
  const { name } = splitTitle(tender.title, tender.buyer);
  const timed = /\d\d:\d\d/.test(deadline);
  const day = deadline.slice(0, 10).replaceAll("-", "");
  const about = [
    t("Buyer: {0}", tidyName(tender.buyer ?? "") || t("Not recorded")),
    t("Number: {0}", tender.tender_id),
    other &&
      t("Careful: the documents and the official notice do not agree. The other date is {0}.", formatDate(t, other)),
    t("This entry does not change when the buyer moves the deadline. Check the official notice."),
    tender.notice_url,
  ].filter(Boolean);
  const alarm = (days: number) => [
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    `DESCRIPTION:${escape(days === 1 ? t("Offer due in 1 day: {0}", name) : t("Offer due in {0} days: {1}", days, name))}`,
    `TRIGGER:-P${days}D`,
    "END:VALARM",
  ];
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Tender AI//Deadlines//EN",
    "BEGIN:VEVENT",
    `UID:${tender.tender_id}@tender-ai`,
    `DTSTAMP:${stamp(now)}`,
    timed ? `DTSTART:${stamp(romeToUtc(deadline))}` : `DTSTART;VALUE=DATE:${day}`,
    `SUMMARY:${escape(t("Offer due: {0}", name))}`,
    `DESCRIPTION:${escape(about.join("\n"))}`,
    ...alarm(7),
    ...alarm(1),
    "END:VEVENT",
    "END:VCALENDAR",
  ];
  return `${lines.map(fold).join("\r\n")}\r\n`;
}
