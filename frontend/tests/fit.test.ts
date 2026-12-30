import { describe, expect, it } from "vitest";

import { fitText } from "@/lib/fit";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

describe("fitText", () => {
  it("gives the score only where it helps to choose", () => {
    expect(fitText(en, { decision: "shortlist", score: 82 })).toBe("Good fit, 82/100");
    expect(fitText(en, { decision: "review", score: 45 })).toBe("Check fit, 45/100");
    expect(fitText(en, { decision: "outside_region", score: 70 })).toBe("Outside your regions");
  });

  it("says nothing about another line of work, a closed tender or no company", () => {
    expect(fitText(en, { decision: "reject", score: 10 })).toBe("");
    expect(fitText(en, { decision: "expired", score: 80 })).toBe("");
    expect(fitText(en, null)).toBe("");
  });
});
