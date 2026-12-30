import { describe, expect, it } from "vitest";

import { checkText, summarize } from "@/lib/summary";
import type { Clause, Profile, RequirementCheck, TenderDetail } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const now = "2026-12-30 14:00";
const clause = (kind: string, title: string, detail: string, change: Partial<Clause> = {}) =>
  ({
    kind,
    title,
    detail,
    source: "Rules",
    document: "a.pdf",
    page: 3,
    excerpt: "…",
    key: title,
    check: null,
    ...change,
  }) as Clause;
const tender = (change: Partial<TenderDetail> = {}) =>
  ({
    tender_id: "1-2026",
    kind: "services",
    buyer: "Comune di Prova",
    place_of_performance: ["ITC4C"],
    estimated_value: 420000,
    currency: "EUR",
    durations: ["24 mesi"],
    deadline: "2027-01-26",
    deadline_at: "2027-01-26 12:00",
    publication_date: "2026-12-10",
    history: [{}],
    document_count: 1,
    unread_documents: 0,
    guarantee: [],
    facts: [],
    eligibility: [],
    penalties: [],
    fit_signals: [],
    checks: [],
    ...change,
  }) as unknown as TenderDetail;
const company = (change: Partial<Profile> = {}): Profile => ({ name: "Rossi", services: {}, ...change });

it("says what the contract is", () => {
  expect(summarize(en, tender(), null, now).sentence).toBe(
    "A services contract for 24 months in Lombardia, worth €420,000. The buyer is Comune di Prova.",
  );
  const bare = tender({ kind: null, buyer: null, place_of_performance: [], estimated_value: null, durations: [] });
  expect(summarize(en, bare, null, now).sentence).toBe("A contract. The value is not stated.");
});

describe("needs", () => {
  const iso = clause("certificate", "ISO 9001", "Required");
  const check = (change: Partial<RequirementCheck>) =>
    ({ key: iso.key, status: "review", text: "", values: [], ...change }) as RequirementCheck;

  it("shows what the server found for the company, with dates and amounts for the reader", () => {
    const checks = [
      check({
        status: "pass",
        text: "Your {0} is valid until {1}",
        values: [
          { kind: "text", value: "UNI EN ISO 9001" },
          { kind: "date", value: "2027-06-30" },
        ],
      }),
    ];
    const line = (profile: Profile | null, change = {}) =>
      summarize(en, tender({ eligibility: [iso], checks, ...change }), profile, now).needs[0];
    expect(line(company())).toMatchObject({
      status: "pass",
      note: "Your UNI EN ISO 9001 is valid until 30 Jun 2027",
    });
    // Without a company, or without a check, nothing is said about it.
    expect(line(null)).toMatchObject({ status: "unknown" });
    expect(line(company(), { checks: [] })).toMatchObject({ status: "unknown" });
    const money = check({ text: "Your turnover in the period is {0}, less than the {1} asked" });
    money.values = ["100000", "1300000.50"].map((value) => ({ kind: "money", value }));
    expect(checkText(TRANSLATORS.it, money)).toMatch(/^Il tuo fatturato nel periodo è 100\.000.€, meno dei 1\.300\.00/);
  });

  it("leaves out repeats and what a person marked as wrong, and keeps the source", () => {
    const bad = clause("turnover", "Minimum turnover", "€9", { check: { result: "wrong" } as Clause["check"] });
    const found = summarize(en, tender({ eligibility: [iso, { ...iso, key: "2" }, bad] }), null, now).needs;
    expect(found).toHaveLength(1);
    expect(found[0]!.clause).toBe(iso);
    expect(found[0]!.note).toBeUndefined();
  });
});

it("puts the worst risks first", () => {
  const fact = { ...clause("deadline", "Deadline for offers", "x"), state: "different", official: "y" };
  const { risks } = summarize(
    en,
    tender({
      facts: [fact] as TenderDetail["facts"],
      deadline_at: "2027-01-02 12:00",
      history: [{}, {}] as TenderDetail["history"],
      penalties: [clause("penalty", "Penalty", "€250 per day")],
      guarantee: ["2%"],
    }),
    null,
    now,
  );
  expect(risks.map((risk) => risk.text)).toEqual([
    "Deadline for offers: the documents and the official notice do not agree",
    "Little time: 3 days left",
    "The deadline moved once, so it can move again",
    "A bid guarantee is asked for. The notice says how much",
    "Penalty: €250 per day",
  ]);
  expect(summarize(en, tender({ document_count: 0 }), null, now).risks[0]!.text).toContain("No buyer documents");
});
