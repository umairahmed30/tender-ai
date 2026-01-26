import { describe, expect, it } from "vitest";

import { daysAgo, daysLeft, documentCount, formatDate, formatMoney, isNew, romeNow, closingDays } from "@/lib/format";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

describe("daysLeft", () => {
  const now = "2027-01-11 11:30";
  it.each([
    ["2027-01-11 12:00", 0],
    ["2027-01-11 11:00", -1],
    ["2027-01-11", 0],
    ["2027-01-12T09:00:00+01:00", 1],
    ["2027-01-10", -1],
    ["2027-03-31 12:00", 79],
    ["soon", null],
    [null, null],
  ])("%s", (value, days) => expect(daysLeft(value, now)).toBe(days));
});

it("uses Italian time", () => {
  expect(romeNow(new Date("2026-12-31T23:30:00Z"))).toBe("2027-01-01 00:30");
  expect(romeNow(new Date("2026-07-01T10:00:00Z"))).toBe("2026-07-01 12:00");
});

it("writes dates, money and counts", () => {
  expect(formatDate(en, "2027-01-11 12:00")).toBe("11 Jan 2027, 12:00");
  expect(formatDate(en, null)).toBe("Not recorded");
  expect(formatMoney(en, 492009, "EUR")).toBe("€492,009");
  expect(formatMoney(en, null, null)).toBe("Value not stated");
  expect([documentCount(en, 0), documentCount(en, 1), documentCount(en, 2)]).toEqual([
    "Notice only",
    "1 document",
    "2 documents",
  ]);
});

it("counts days across a new year", () => {
  const now = "2027-01-02 09:00";
  expect([daysAgo(1, now), daysAgo(7, now)]).toEqual(["2027-01-02", "2026-12-27"]);
  expect(isNew("2027-01-01 00:10", now)).toBe(true);
  expect(isNew("2026-12-31 23:50", now)).toBe(false);
  expect(isNew(null, now)).toBe(false);
});

describe("closingDays", () => {
  const now = "2026-12-30 14:00";

  it("counts from today in Italy", () => {
    expect(closingDays("today", now)).toEqual(["2026-12-30", "2026-12-30"]);
    expect(closingDays("week", now)).toEqual(["2026-12-30", "2027-01-06"]);
  });

  it("takes one day and refuses anything else", () => {
    expect(closingDays("2027-01-11", now)).toEqual(["2027-01-11", "2027-01-11"]);
    for (const wrong of ["", "2027-02-31", "2027-1-1", "toString"]) expect(closingDays(wrong, now)).toBeNull();
  });
});
