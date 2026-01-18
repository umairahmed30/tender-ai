import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { EMPTY_FORM, fromProfile, parseAmount, savedForm, splitWords, toProfile, turnoverYears } from "@/lib/company";
import type { Catalogue } from "@/lib/types";

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const catalogue: Catalogue = read("../../backend/tender_ai/api/catalogue.json");

describe("parseAmount", () => {
  it.each([
    ["1.200.000", 1200000],
    ["1,200,000.50", 1200000.5],
    ["1.200,5", 1200.5],
    ["€ 250 000", 250000],
    ["0", 0],
    ["12.5", 12.5],
  ])("reads %s", (text, amount) => expect(parseAmount(text)).toBe(amount));

  it.each(["", "-5", "1.2.3", "1.200,000", "1e6", "lots"])("refuses %j", (text) =>
    expect(parseAmount(text)).toBeNull(),
  );
});

it("splits words and drops repeats", () => {
  expect(splitWords("tombini, Tombini ,\n opere   edili;")).toEqual(["tombini", "opere edili"]);
});

it("offers six years and keeps older saved ones", () => {
  expect(turnoverYears("2027-01-02", EMPTY_FORM)).toEqual(["2026", "2025", "2024", "2023", "2022", "2021"]);
  expect(turnoverYears("2027-01-02", { ...EMPTY_FORM, turnover: { "2019": "1", x: "2" } })).toContain("2019");
});

describe("profile", () => {
  const form = {
    ...EMPTY_FORM,
    name: " Rossi ",
    services: ["Cleaning"],
    words: "tombini",
    cpv: "4542",
    regions: ["Lazio"],
    certificates: ["ISO 9001"],
    turnover: { "2025": "1.200.000", "2024": "" },
  };

  it("is built from the form", () => {
    const profile = toProfile(form, catalogue);
    expect(profile).toMatchObject({
      name: "Rossi",
      regions: ["Lazio"],
      certifications: ["ISO 9001"],
      annual_turnover_eur_ex_vat: { "2025": 1200000 },
    });
    expect(Object.keys(profile.services)).toEqual(["Cleaning", "Your words"]);
    expect(profile.cpv_prefixes).toContain("4542");
  });

  it("leaves out what was not entered", () => {
    expect(toProfile({ ...EMPTY_FORM, words: "tombini" }, catalogue)).toEqual({
      name: "My company",
      services: { "Your words": ["tombini"] },
    });
  });

  it("survives a save and a load", () => {
    const profile = toProfile(form, catalogue);
    const loaded = fromProfile(JSON.parse(JSON.stringify(profile)), catalogue);
    expect(toProfile(loaded, catalogue)).toEqual(profile);
  });

  it("explains bad input", () => {
    expect(() => toProfile(EMPTY_FORM, catalogue)).toThrow("at least one kind of work");
    expect(() => toProfile({ ...form, cpv: "abc" }, catalogue)).toThrow("not a CPV code");
    expect(() => toProfile({ ...form, turnover: { "2025": "lots" } }, catalogue)).toThrow("2025");
  });

  it("loads the example used on the command line", () => {
    const loaded = fromProfile(read("../../backend/examples/company.json"), catalogue);
    expect(loaded.regions).toEqual(["Calabria", "Basilicata"]);
    expect(loaded.words).toContain("personale temporaneo");
    expect(loaded.turnover["2025"]).toBe("260,000");
  });

  it.each([null, [], {}, { services: { a: "x" } }])("refuses a wrong file: %j", (value) => {
    expect(() => fromProfile(value, catalogue)).toThrow("not a company file");
  });
});

it.each([null, "", "[1", "[]", "3", '{"services":"x","turnover":[1]}'])("ignores damaged storage: %j", (text) => {
  expect(savedForm(text)).toEqual(EMPTY_FORM);
});
