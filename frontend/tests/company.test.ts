import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import {
  EMPTY_CERTIFICATE,
  EMPTY_CONTRACT,
  EMPTY_FORM,
  fromProfile,
  parseAmount,
  savedForm,
  splitWords,
  toProfile,
  turnoverYears,
  endingCertificates,
  missingParts,
} from "@/lib/company";
import type { Catalogue } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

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
    const profile = toProfile(en, form, catalogue);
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
    expect(toProfile(en, { ...EMPTY_FORM, words: "tombini" }, catalogue)).toEqual({
      name: "My company",
      services: { "Your words": ["tombini"] },
    });
  });

  it("survives a save and a load", () => {
    const profile = toProfile(en, form, catalogue);
    const loaded = fromProfile(en, JSON.parse(JSON.stringify(profile)), catalogue);
    expect(toProfile(en, loaded, catalogue)).toEqual(profile);
  });

  it("explains bad input", () => {
    expect(() => toProfile(en, EMPTY_FORM, catalogue)).toThrow("at least one kind of work");
    expect(() => toProfile(en, { ...form, cpv: "abc" }, catalogue)).toThrow("not a CPV code");
    expect(() => toProfile(en, { ...form, turnover: { "2025": "lots" } }, catalogue)).toThrow("2025");
  });

  it("loads the example used on the command line", () => {
    const loaded = fromProfile(en, read("../../backend/examples/company.json"), catalogue);
    expect(loaded.regions).toEqual(["Calabria", "Basilicata"]);
    expect(loaded.words).toContain("personale temporaneo");
    expect(loaded.turnover["2025"]).toBe("260,000");
  });

  it.each([null, [], {}, { services: { a: "x" } }])("refuses a wrong file: %j", (value) => {
    expect(() => fromProfile(en, value, catalogue)).toThrow("not a company file");
  });
});

it.each([null, "", "[1", "[]", "3", '{"services":"x","turnover":[1]}'])("ignores damaged storage: %j", (text) => {
  expect(savedForm(text)).toEqual(EMPTY_FORM);
});

it("lists what is still missing from a company", () => {
  expect(missingParts(en, EMPTY_FORM)).toEqual([
    "regions (now all of Italy)",
    "yearly turnover",
    "certificates",
    "past contracts",
    "extra words or CPV codes",
  ]);
  const form = { ...EMPTY_FORM, regions: ["Lazio"], turnover: { 2025: " " }, certificates: ["ISO 9001"], cpv: "9091" };
  expect(missingParts(en, form)).toEqual(["yearly turnover", "past contracts"]);
  const contracts = [{ ...EMPTY_CONTRACT, title: "Scuole", ended: "2024", amount: "1" }];
  expect(missingParts(en, { ...form, contracts, turnover: { 2025: "1,000" } })).toEqual([]);
});

describe("certificates and past contracts", () => {
  const form = {
    ...EMPTY_FORM,
    name: "Rossi",
    services: ["Cleaning"],
    certificates: ["ISO 9001", "ISO 14001"],
    // A date of a certificate that was unticked is left out.
    certificateDates: { "ISO 9001": "2027-06-30", "ISO 45001": "2027-01-01" },
    contracts: [{ ...EMPTY_CONTRACT, title: " Scuole ", ended: "2024", amount: "1.200.000" }, EMPTY_CONTRACT],
  };

  it("are saved and read back", () => {
    const profile = toProfile(en, form, catalogue);
    expect(profile.certificate_expiry).toEqual({ "ISO 9001": "2027-06-30" });
    expect(profile.past_contracts).toEqual([{ title: "Scuole", ended: 2024, amount_eur: 1200000 }]);
    expect(toProfile(en, fromProfile(en, profile, catalogue), catalogue)).toEqual(profile);
    expect(savedForm(JSON.stringify(form))).toEqual(form);
    expect(toProfile(en, { ...form, contracts: [], certificateDates: {} }, catalogue)).not.toHaveProperty(
      "past_contracts",
    );
  });

  it.each([
    [{ title: "", ended: "2024", amount: "1" }, /title/],
    [{ title: "A", ended: "24", amount: "1" }, /year/],
    [{ title: "A", ended: "2024", amount: "lots" }, /amount/],
    [{ title: "A", amount: "1", start: "2025-02-01", end: "2025-01-01" }, /before it started/],
    [{ title: "A", ended: "2024", amount: "1", cpv: "pulizia" }, /CPV/],
  ])("explains what is missing in %j", (row, message) =>
    expect(() => toProfile(en, { ...form, contracts: [{ ...EMPTY_CONTRACT, ...row }] }, catalogue)).toThrow(message),
  );

  it("keep their details, and leave out the empty ones", () => {
    const full = {
      ...form,
      certificateDetails: {
        "ISO 9001": { ...EMPTY_CERTIFICATE, issuer: " DNV ", scope: "Pulizia", issued: "2024-07-01" },
        "ISO 14001": EMPTY_CERTIFICATE,
        "ISO 45001": { ...EMPTY_CERTIFICATE, number: "unticked" },
      },
      contracts: [
        {
          ...EMPTY_CONTRACT,
          title: "Scuole",
          amount: "90.000",
          buyer: "Comune",
          start: "2024-01-01",
          end: "2025-06-30",
          services: ["Cleaning"],
          cpv: "9091, 90911200",
          role: "lead",
          file: "contratto.pdf",
        },
      ],
    };
    const profile = toProfile(en, full, catalogue);
    expect(profile.certificate_details).toEqual({
      "ISO 9001": { issuer: "DNV", scope: "Pulizia", issued: "2024-07-01" },
    });
    expect(profile.past_contracts).toEqual([
      {
        title: "Scuole",
        ended: 2025,
        amount_eur: 90000,
        buyer: "Comune",
        start: "2024-01-01",
        end: "2025-06-30",
        services: ["Cleaning"],
        cpv: ["9091", "90911200"],
        role: "lead",
        file: "contratto.pdf",
      },
    ]);
    expect(toProfile(en, fromProfile(en, profile, catalogue), catalogue)).toEqual(profile);
    expect(savedForm(JSON.stringify(full))).toEqual(full);
    const late = { ...full, certificateDates: { "ISO 9001": "2024-01-01" } };
    expect(() => toProfile(en, late, catalogue)).toThrow(/before it was issued/);
  });

  it("warn two months before the end", () => {
    const profile = { name: "R", services: {}, certifications: ["a", "b", "c", "d"] };
    const dates = { a: "2026-12-01", b: "2027-02-28", c: "2027-03-01" };
    expect(endingCertificates({ ...profile, certificate_expiry: dates }, "2026-12-30")).toEqual(["a", "b"]);
    expect(endingCertificates(profile, "2026-12-30")).toEqual([]);
  });
});
