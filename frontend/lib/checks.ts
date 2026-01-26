import { csv } from "./csv";
import { formatDate, formatMoney } from "./format";
import type { T } from "./i18n/translate";
import type { Check, Cited, Clause, FactState, KeyFact, TenderDetail } from "./types";

/** One finding on the requirements screen: a fact of the notice or a rule of the documents. */
export type Finding = (Clause | KeyFact) & {
  state?: FactState;
  official?: string | null;
  others?: Cited[];
  unclear?: boolean;
};

export interface Group {
  title: string;
  items: Finding[];
  empty: string;
}

/** How a fact in the documents relates to the official notice. */
export const STATES: Record<FactState, string> = {
  same: "Same as the official notice",
  earlier: "The documents show an earlier date",
  different: "Differs from the official notice",
  documents_only: "The official notice does not say",
  missing: "Not found in the documents",
};

/** What a person can decide about a finding. */
export const RESULTS: Record<Check["result"], { badge: string; done: string }> = {
  verified: { badge: "Verified", done: "Verified" },
  wrong: { badge: "Wrong", done: "Marked as wrong" },
  settled: { badge: "Settled", done: "Buyer's answer recorded" },
};

/** The documents and the notice say different things. */
export const isConflict = (item: Finding) => item.state === "different" || item.state === "earlier";

/** Nobody knows yet which one is right. Confirming what the document says does not solve that. */
export const isOpenConflict = (item: Finding) =>
  isConflict(item) && item.check?.result !== "wrong" && item.check?.result !== "settled";

/** Write a value the way people read it. */
export function showValue(t: T, kind: string, value: string): string {
  if (kind === "deadline") return formatDate(t, value);
  if (kind === "contract_value") return formatMoney(t, Number(value), "EUR", 2);
  return t(value);
}

/** All findings of a tender, by subject. The screen, the printed page and the CSV file use the same groups. */
export function findingGroups(tender: TenderDetail): Group[] {
  return [
    { title: "Key facts", items: tender.facts, empty: "" },
    {
      title: "Who can bid",
      items: tender.eligibility,
      empty: "No clear rule found. There may still be one, so check the files.",
    },
    {
      title: "Penalties",
      items: tender.penalties,
      empty: "No clear penalty found. There may still be one, so check the contract terms.",
    },
    {
      title: "How the winner is chosen",
      items: tender.award,
      empty: "Not found in the documents. Look for “criterio di aggiudicazione”.",
    },
  ];
}

/** The address that opens one page of a document, with the words marked. */
export function pageLink(
  base: string,
  { document, page, excerpt }: Pick<Cited, "document" | "page" | "excerpt">,
): string {
  // The words after "…" stand together on the page.
  const quote = excerpt.split(" … ").at(-1)!.slice(0, 200);
  return `${base}/requirements?${new URLSearchParams({ doc: document, page: String(page), quote })}`;
}

/** The findings as a CSV file, for Excel and for people without this app. */
export function toCsv(t: T, groups: Group[]): string {
  const rows: (string | number)[][] = [
    [
      "Group",
      "Subject",
      "Documents say",
      "Official notice",
      "File",
      "Page",
      "Italian text",
      "Check",
      "By",
      "On",
      "Note",
    ].map((name) => t(name)),
  ];
  for (const { title, items } of groups) {
    for (const item of items) {
      const { check } = item;
      rows.push([
        t(title),
        t(item.title),
        item.detail ? showValue(t, item.kind, item.detail) : t("Not found"),
        item.official ? showValue(t, item.kind, item.official) : "",
        item.source,
        item.page || "",
        item.excerpt,
        check ? t(RESULTS[check.result].badge) : item.key ? t("To check") : "",
        check?.person ?? "",
        check ? formatDate(t, check.at) : "",
        check?.note ?? "",
      ]);
    }
  }
  return csv(rows);
}
