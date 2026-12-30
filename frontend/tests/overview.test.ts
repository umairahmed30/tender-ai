import { describe, expect, it } from "vitest";

import { describeChecks, describeConflicts, describeFiles } from "@/lib/overview";
import type { TenderDocument } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const files = [{ pages: 10 }, { pages: 5 }] as TenderDocument[];

describe("the strip above a tender", () => {
  it("says how far the check by a person is", () => {
    expect(describeChecks(en, { checked: 0, total: 12 }).main).toBe("Not checked yet");
    expect(describeChecks(en, { checked: 4, total: 12 })).toEqual({
      good: false,
      main: "4 of 12 checked",
      more: "8 still to read",
    });
    expect(describeChecks(en, { checked: 0, total: 0 }).main).toBe("Nothing to check yet");
  });

  it("keeps the warning when everything is checked", () => {
    expect(describeChecks(en, { checked: 12, total: 12 }).more).toBe("Some rules may still be missing");
  });

  it("says which files are there", () => {
    const tender = { document_count: 2, documents: files, reading: false, unread_documents: 0 };
    expect(describeFiles(en, tender)).toEqual({ good: true, main: "2 documents", more: "15 pages read" });
    expect(describeFiles(en, { ...tender, unread_documents: 1 }).more).toBe("1 not read yet");
    expect(describeFiles(en, { ...tender, reading: true }).more).toBe("Being read now");
    expect(describeFiles(en, { ...tender, document_count: 0 }).main).toBe("Only the notice");
  });

  it("counts conflicts", () => {
    expect([1, 7].map((count) => describeConflicts(en, count))).toEqual(["1 conflict", "7 conflicts"]);
  });
});
