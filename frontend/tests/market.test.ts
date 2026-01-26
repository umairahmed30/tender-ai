import { describe, expect, it } from "vitest";

import { TRANSLATORS } from "@/lib/i18n/translate";
import { apiQuery, describeCovered, readFilter, winnerNames } from "@/lib/market";

const en = TRANSLATORS.en;
const company = { id: 7 };

describe("the choice on the market page", () => {
  it("starts with the work of the company, or with everything", () => {
    expect(readFilter({}, company)).toEqual({ view: "winners", work: "company", region: "" });
    expect(readFilter({})).toMatchObject({ work: "all" });
    expect(readFilter({ view: "toString", work: "Cleaning", region: ["a", "b"] }, company)).toEqual({
      view: "winners",
      work: "Cleaning",
      region: "",
    });
  });

  it("is sent as the server wants it", () => {
    expect(`${apiQuery({ work: "company", region: "Lazio" }, company)}`).toBe("company=7&region=Lazio");
    expect(`${apiQuery({ work: "Green areas", region: "" }, company)}`).toBe("work=Green+areas");
    // The company was deleted in the meantime.
    expect(`${apiQuery({ work: "company", region: "" })}`).toBe("");
    expect(`${apiQuery({ work: "all", region: "" }, company)}`).toBe("");
  });
});

it("names groups together and private persons not at all", () => {
  const one = (name: string, person = false) => ({ name, code: "", person });
  const winners = [
    { amount: 1, members: [one("ALFA"), one("BETA")] },
    { amount: null, members: [one("", true)] },
  ];
  expect(winnerNames(en, { winners })).toBe("ALFA + BETA, a private person");
});

it("says which days are read", () => {
  const days = { since: "2026-12-01", until: "2026-12-30" };
  expect(describeCovered(en, { results: days, early: days })).toBe("ANAC: 1 Dec 2026 to 30 Dec 2026");
  expect(describeCovered(en, {})).toBe("");
});
