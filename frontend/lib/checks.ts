import { formatDate, formatMoney } from "./format";
import type { Check, Clause, FactState, KeyFact, TenderDetail } from "./types";

/** One finding on the requirements screen: a fact of the notice or a rule of the documents. */
export type Finding = (Clause | KeyFact) & { state?: FactState; official?: string | null };

export interface Group {
  title: string;
  items: Finding[];
  empty: string;
}

export const STATES: Record<FactState, string> = {
  same: "Same as the official notice",
  earlier: "The documents show an earlier date",
  different: "Differs from the official notice",
  documents_only: "The official notice does not say",
  missing: "Not found in the documents",
};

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
export function showValue(kind: string, value: string): string {
  if (kind === "deadline") return formatDate(value);
  if (kind === "contract_value") return formatMoney(Number(value), "EUR", 2);
  return value;
}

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
  ];
}

const cell = (value: string | number) => {
  // A leading sign would make a spreadsheet run the text as a formula.
  const text = String(value).replace(/^(?=[=+\-@\t\r])/, "'");
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
};

/** The findings as a CSV file, for Excel and for people without this app. */
export function toCsv(groups: Group[]): string {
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
    ],
  ];
  for (const { title, items } of groups) {
    for (const item of items) {
      const { check } = item;
      rows.push([
        title,
        item.title,
        item.detail ? showValue(item.kind, item.detail) : "Not found",
        item.official ? showValue(item.kind, item.official) : "",
        item.source,
        item.page || "",
        item.excerpt,
        check ? RESULTS[check.result].badge : item.key ? "To check" : "",
        check?.person ?? "",
        check ? formatDate(check.at) : "",
        check?.note ?? "",
      ]);
    }
  }
  // Excel needs the mark at the start to read Italian letters.
  return `\uFEFF${rows.map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`;
}
