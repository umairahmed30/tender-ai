import { expect, it } from "vitest";

import { reasons } from "@/lib/reasons";
import type { Match } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const region = (status: string, detail: string) =>
  reasons(en, {
    signals: [{ name: "region", status, detail, evidence: [], weight: 10 }],
    documents: 1,
  } as unknown as Match).find((reason) => reason.status === status && /region|work is/i.test(reason.text))?.text;

it("says where the work is without codes", () => {
  expect(region("fail", "Notice place (Lazio, ITI43) is outside profile regions (Lombardia).")).toBe(
    "The work is in Lazio, outside your regions (Lombardia)",
  );
  expect(region("fail", "Notice place (Lazio, Umbria, ITI43, ITI21, ITI2) is outside profile regions (Veneto).")).toBe(
    "The work is in Lazio, Umbria, outside your regions (Veneto)",
  );
  expect(region("fail", "Notice place (DE30) is outside profile regions (Lazio).")).toBe(
    "The work is in DE30, outside your regions (Lazio)",
  );
  expect(region("pass", "Region matched: Lombardia (notice place: Lombardia, ITC4C).")).toBe(
    "In your regions: Lombardia",
  );
});
