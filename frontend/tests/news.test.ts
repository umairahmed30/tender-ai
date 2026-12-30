import { expect, it } from "vitest";

import { describeChange, describeNews, newestChange } from "@/lib/news";
import type { Alert, Change } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const change = (kind: Change["kind"], found_at = "2026-12-28 08:00"): Change => ({
  kind,
  before: null,
  after: null,
  found_at,
});
const alert = (changes: Change[], seen = false): Alert => ({
  tender_id: "1-2026",
  title: null,
  buyer: null,
  deadline: null,
  estimated_value: null,
  currency: null,
  document_count: 0,
  decision: "shortlist",
  bid_status: null,
  seen,
  changes,
});

it("counts unread tenders by what happened", () => {
  const alerts: Alert[] = [
    { ...alert([change("new")]), decision: "review" },
    alert([change("deadline"), change("documents")]),
    alert([change("new")], true),
  ];
  expect(describeNews(en, alerts)).toBe("1 new tender (0 good fits), 1 deadline moved, 1 got new documents");
  expect(describeNews(en, [alert([change("new")]), alert([change("new")])])).toBe("2 new tenders (2 good fits)");
  expect(describeNews(en, [alert([change("new")], true)])).toBe("Nothing unread");
});

it("says when a deadline moved", () => {
  const moved = { ...change("deadline"), before: "2027-01-08 12:00", after: "2027-01-20 16:00" };
  expect(describeChange(en, moved, "review")).toBe("Deadline moved from 8 Jan 2027, 12:00 to 20 Jan 2027, 16:00");
});

it("finds the newest change", () => {
  expect(newestChange([alert([change("new", "2026-12-27 08:00")]), alert([change("new", "2026-12-28 07:00")])])).toBe(
    "2026-12-28 07:00",
  );
  expect(newestChange([])).toBe("");
});
