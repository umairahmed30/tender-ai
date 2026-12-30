import { expect, it } from "vitest";

import { calendarFile, romeToUtc, workingDeadline } from "@/lib/calendar";
import type { TenderDetail } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const tender = (change = {}) =>
  ({
    tender_id: "1-2026",
    title: "Italia – Pulizia – Servizio di pulizia, scuole; lotto 1",
    buyer: "Comune di Prova",
    deadline: "2027-01-26",
    deadline_at: "2027-01-26 12:00",
    facts: [],
    notice_url: "https://ted.europa.eu/it/notice/-/detail/1-2026",
    ...change,
  }) as unknown as TenderDetail;
const conflict = (detail: string) => [{ kind: "deadline", state: "different", detail, check: null }];

it("turns Italian time into world time, in winter and in summer", () => {
  expect(romeToUtc("2027-01-26 12:00").toISOString()).toBe("2027-01-26T11:00:00.000Z");
  expect(romeToUtc("2027-07-01 12:00").toISOString()).toBe("2027-07-01T10:00:00.000Z");
  // The clocks change at two in the morning on this day.
  expect(romeToUtc("2027-03-28 12:00").toISOString()).toBe("2027-03-28T10:00:00.000Z");
});

it("writes a file that calendars can read", () => {
  const file = calendarFile(en, tender(), new Date("2026-12-30T10:00:00Z"))!;
  expect(file).toContain("DTSTART:20270126T110000Z\r\n");
  expect(file).toContain("TRIGGER:-P7D");
  const plain = file.replaceAll("\r\n ", "");
  expect(plain).toContain("SUMMARY:Offer due: Servizio di pulizia\\, scuole\\; lotto 1");
  expect(plain).toContain("does not change when the buyer moves the deadline");
  for (const line of file.split("\r\n")) expect(new TextEncoder().encode(line).length).toBeLessThanOrEqual(75);
});

it("uses a whole day without a time, and nothing without a date", () => {
  expect(calendarFile(en, tender({ deadline_at: null }))).toContain("DTSTART;VALUE=DATE:20270126");
  expect(calendarFile(en, tender({ deadline_at: null, deadline: null }))).toBeNull();
});

it("works to the earlier date while the documents disagree", () => {
  const early = tender({ facts: conflict("2027-01-20 12:00") });
  expect(workingDeadline(early)).toEqual({ deadline: "2027-01-20 12:00", other: "2027-01-26 12:00" });
  expect(workingDeadline(tender({ facts: conflict("2027-02-02 12:00") })).deadline).toBe("2027-01-26 12:00");
  expect(calendarFile(en, early)!.replaceAll("\r\n ", "")).toContain("The other date is 26 Jan 2027\\, 12:00");
});
