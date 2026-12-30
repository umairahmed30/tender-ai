import { csv } from "./csv";
import { formatDate } from "./format";
import type { T } from "./i18n/translate";
import { checkText } from "./summary";
import type { BidCheck, BidNeed, NeedStatus, Status } from "./types";

/** "Satisfied" always says by whose data, because it is no promise about the bid. */
export const NEED_STATUS: Record<NeedStatus, string> = {
  missing: "Missing",
  review: "Needs review",
  satisfied: "Satisfied by our data",
};

/** The mark beside each line. */
export const NEED_MARKS: Record<NeedStatus, Status> = { missing: "fail", review: "review", satisfied: "pass" };

const GROUPS: Record<BidNeed["group"], string> = {
  deadline: "Deadline",
  documents: "Documents to hand in",
  requirements: "Who can bid",
  award: "How the winner is chosen",
};
const ORDER: NeedStatus[] = ["missing", "review", "satisfied"];

/** The lines by subject, the missing ones first. Subjects without lines are left out. */
export function needGroups(items: BidNeed[]): { title: string; items: BidNeed[] }[] {
  return (Object.keys(GROUPS) as BidNeed["group"][]).flatMap((group) => {
    const own = items.filter((item) => item.group === group);
    own.sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status));
    return own.length ? [{ title: GROUPS[group], items: own }] : [];
  });
}

/** The whole check as a CSV file. The warning is its first line, so that it travels with the file. */
export function checkToCsv(t: T, check: BidCheck, now: string): string {
  const place = ({ source, notice_url }: Pick<BidNeed, "source" | "notice_url">) =>
    source ? [source.document, source.page, source.excerpt] : [notice_url ?? "", "", ""];
  const head = ["Group", "Subject", "Status", "Reason", "File", "Page", "Italian text", "Company data"];
  return csv([
    [t(check.warning)],
    [t("Made on {0}", formatDate(t, now))],
    head.map((name) => t(name)),
    ...needGroups(check.items).flatMap(({ title, items }) =>
      items.map((item) => [
        t(title),
        [t(item.title), item.asks && t(item.asks)].filter(Boolean).join(": "),
        t(NEED_STATUS[item.status]),
        checkText(t, item),
        ...place(item),
        item.records.map((record) => record.name).join("; "),
      ]),
    ),
    ...check.problems.map((problem) => [
      t("Does not fit together"),
      "",
      t(NEED_STATUS.review),
      checkText(t, problem),
      ...place(problem),
      "",
    ]),
  ]);
}
