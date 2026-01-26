import { expect, it } from "vitest";

import { type Finding, isConflict, isOpenConflict, showValue, toCsv } from "@/lib/checks";
import { initials } from "@/lib/person";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const finding = (change: Partial<Finding>): Finding => ({
  kind: "turnover",
  title: "Minimum turnover",
  detail: "€1,800,000.00",
  source: "Disciplinare di gara",
  document: "a.pdf",
  page: 12,
  excerpt: "non inferiore a € 1.800.000,00",
  key: "k",
  check: null,
  ...change,
});

it("shows values the way people read them", () => {
  expect(showValue(en, "deadline", "2027-01-26 13:00")).toBe("26 Jan 2027, 13:00");
  expect(showValue(en, "contract_value", "2500000.50")).toBe("€2,500,000.50");
  expect(showValue(en, "contract_value", "2500000.00")).toBe("€2,500,000");
  expect(showValue(en, "cpv", "90910000-9")).toBe("90910000-9");
});

it("knows what is a conflict", () => {
  expect(isConflict(finding({ state: "different" }))).toBe(true);
  expect(isConflict(finding({ state: "same" }))).toBe(false);
  expect(isConflict(finding({}))).toBe(false);
  const decided = (result: string) => finding({ state: "different", check: { result } as Finding["check"] });
  expect(["verified", "wrong", "settled"].map((result) => isOpenConflict(decided(result)))).toEqual([
    true,
    false,
    false,
  ]);
});

it("writes a list that a spreadsheet can open safely", () => {
  const check = { result: "wrong", note: '=HYPERLINK("x")', person: "Ali", at: "2026-12-29 16:00" } as Finding["check"];
  const text = toCsv(en, [
    { title: "Who can bid", items: [finding({ check }), finding({ excerpt: 'a "b"\nc' })], empty: "" },
  ]);
  const [head, first] = text.split("\r\n");
  expect(head!.startsWith("\uFEFFGroup,Subject")).toBe(true);
  expect(first).toContain('Wrong,Ali,"29 Dec 2026, 16:00","\'=HYPERLINK(""x"")"');
  expect(text).toContain('"a ""b""\nc",To check');
});

it("makes initials", () => {
  expect(initials("muhammad shehroz khan")).toBe("MS");
  expect(initials("")).toBe("");
});
