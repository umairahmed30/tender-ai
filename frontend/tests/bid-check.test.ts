import { describe, expect, it } from "vitest";

import { checkToCsv, NEED_STATUS, needGroups } from "@/lib/bid-check";
import { TRANSLATORS } from "@/lib/i18n/translate";
import { fromDocuments } from "@/lib/tasks";
import type { BidCheck, BidNeed } from "@/lib/types";

const need = (change: Partial<BidNeed>): BidNeed => ({
  group: "documents",
  title: "Application form",
  asks: "",
  status: "missing",
  text: "Asked for. Not ticked off in your checklist",
  values: [],
  detail: "",
  source: { source: "Rules", document: "a.pdf", page: 3, excerpt: "domanda di partecipazione" },
  notice_url: null,
  key: "",
  records: [],
  task: null,
  ...change,
});
const check: BidCheck = {
  warning:
    "This is not a confirmation that the bid is complete or may be sent. A person must read the documents, and check every deadline, amount and requirement, before bidding.",
  counts: { satisfied: 1, missing: 1, review: 0 },
  items: [
    need({ status: "satisfied", title: "Technical proposal" }),
    need({}),
    need({
      group: "deadline",
      title: "Deadline for offers",
      text: "The offer must arrive by {0}",
      values: [{ kind: "date", value: "2027-01-26 12:00" }],
      source: null,
      notice_url: "https://ted.europa.eu/1",
    }),
  ],
  problems: [
    { text: "{0} ended on {1}", values: [], detail: "", source: null, notice_url: null, key: "", section: "" },
  ],
};

describe("the bid check", () => {
  it("shows what is missing first", () => {
    const groups = needGroups(check.items);
    expect(groups.map((group) => group.title)).toEqual(["Deadline", "Documents to hand in"]);
    expect(groups[1]!.items.map((item) => item.status)).toEqual(["missing", "satisfied"]);
  });

  it("keeps the warning and every source in the file", () => {
    const rows = checkToCsv(TRANSLATORS.en, check, "2026-12-30 10:00").split("\r\n");
    expect(rows[0]).toContain("A person must read the documents");
    expect(rows[3]).toContain("https://ted.europa.eu/1");
    expect(rows[3]).toContain("26 Jan 2027");
    expect(rows[4]).toContain("a.pdf,3,domanda di partecipazione");
    expect(rows[6]).toContain("Does not fit together");
    expect(checkToCsv(TRANSLATORS.it, check, "2026-12-30")).toContain("Una persona deve leggere i documenti");
  });

  it("never says that a bid is ready", () => {
    expect(Object.values(NEED_STATUS).join(" ")).not.toMatch(/ready|complete|compliant|eligible/i);
  });

  it("does not look for a rule behind a document of the checklist", () => {
    expect(["doc:Application form", "step:dgue", "", "ab12"].map(fromDocuments)).toEqual([false, false, false, true]);
  });
});
