import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { describeLabel, FIELDS, readAnswer } from "@/lib/labels";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

describe("describeLabel", () => {
  it.each([
    ["turnover", "1800000", "€1,800,000"],
    ["turnover", "x1", "Equal to the contract value"],
    ["turnover", "266000 or x1", "€266,000 or equal to the contract value"],
    ["turnover", "x0.05", "5% of the contract value"],
    ["turnover", "x2", "2 times the contract value"],
    ["similar_work", "1 contracts", "1 contract"],
    ["penalty_rate", "0.5–1.5‰", "0.5–1.5‰"],
    ["cpv", "33190000-8", "33190000-8"],
    ["deadline", "2027-01-28 09:00", "28 Jan 2027, 09:00"],
    ["penalty_cap", null, "Not mentioned in the documents"],
  ])("says %s %s in plain words", (field, value, text) => expect(describeLabel(en, field, value)).toBe(text));

  it("covers every field in the label files", () => {
    for (const name of ["unseen", "new", "fresh", "heldout", "tune"]) {
      const cases = JSON.parse(
        readFileSync(new URL(`../../backend/benchmarks/labels/${name}.json`, import.meta.url), "utf8"),
      );
      for (const { requirements, expected } of cases) {
        for (const field of Object.keys({ ...requirements, ...expected })) expect(FIELDS).toHaveProperty(field);
      }
    }
  });
});

describe("readAnswer", () => {
  it.each([
    ["amount", "1.800.000,00", "1800000"],
    ["amount", "€ 268.524,59", "268524.59"],
    ["times", "0,5", "x0.5"],
    ["contracts", "2", "2 contracts"],
    ["percent", "10%", "10%"],
    ["percent", "2", "2%"],
    ["penalty", "1,5 ‰", "1.5‰"],
    ["penalty", "€ 250", "€250"],
    ["duration", "36 Mesi", "36 mesi"],
    ["stated", "", "stated"],
  ] as const)("reads %s %j", (form, text, value) => expect(readAnswer(form, text)).toBe(value));

  it.each([
    ["amount", "lots"],
    ["penalty", "250"],
    ["contracts", "0"],
    ["date", "28/01/2027"],
    ["cpv", "331"],
    ["duration", "36"],
  ] as const)("refuses %s %j", (form, text) => expect(readAnswer(form, text)).toBeNull());
});
