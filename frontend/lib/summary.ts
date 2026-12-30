import { isOpenConflict } from "./checks";
import { countOf, daysLeft, showDuration, formatDate, formatMoney, leftText, romeNow } from "./format";
import type { T } from "./i18n/translate";
import { type Reason, reasons } from "./reasons";
import { regionNames, tidyName } from "./titles";
import type { Clause, Profile, RequirementCheck, Status, TenderDetail } from "./types";

/** One line of the summary. It always leads to the page or the notice that it comes from. */
export interface Line {
  text: string;
  /** What our own data says about it. Never a promise that the requirement is met. */
  note?: string;
  status: Status;
  clause?: Clause;
}

export interface Summary {
  sentence: string;
  needs: Line[];
  risks: Line[];
  company: Reason[];
}

const NEEDS = ["turnover", "similar_work", "certificate", "soa", "registration", "insurance"];
const wrong = (clause: Clause) => clause.check?.result === "wrong";

/** Put the saved facts of a tender together. No AI: each line repeats something found before. */
export function summarize(t: T, tender: TenderDetail, profile: Profile | null, now = romeNow()): Summary {
  return {
    sentence: describeContract(t, tender),
    needs: needs(t, tender, profile),
    risks: risks(t, tender, now),
    company: profile
      ? reasons(t, {
          signals: tender.fit_signals.filter((signal) => signal.name !== "eligibility"),
          documents: tender.document_count,
        })
      : [],
  };
}

function describeContract(t: T, tender: TenderDetail): string {
  const time = tender.durations.length === 1 ? t(" for {0}", showDuration(t, tender.durations[0]!)) : "";
  const region = regionNames(t, tender.place_of_performance);
  const place = region ? t(" in {0}", region) : "";
  const value = tender.estimated_value
    ? t(", worth {0}", formatMoney(t, tender.estimated_value, tender.currency))
    : t(". The value is not stated");
  const buyer = tidyName(tender.buyer ?? "");
  return `${t(tender.kind ? `A ${tender.kind} contract` : "A contract")}${time}${place}${value}.${buyer ? t(" The buyer is {0}.", buyer) : ""}`;
}

function needs(t: T, tender: TenderDetail, profile: Profile | null): Line[] {
  const seen = new Set<string>();
  const found: Line[] = [];
  const checks = new Map(tender.checks.map((check) => [check.key, check]));
  for (const clause of tender.eligibility) {
    const text = `${t(clause.title)}: ${t(clause.detail)}`;
    // The same rule can stand in two documents, and a person may have found it to be wrong.
    if (!NEEDS.includes(clause.kind) || wrong(clause) || seen.has(text)) continue;
    seen.add(text);
    const check = profile && checks.get(clause.key);
    found.push({ text, clause, status: check ? check.status : "unknown", ...(check && { note: checkText(t, check) }) });
  }
  return found.sort((a, b) => NEEDS.indexOf(a.clause!.kind) - NEEDS.indexOf(b.clause!.kind));
}

/** The reason of a check, with its dates and amounts written for the reader. */
export function checkText(t: T, { text, values }: Pick<RequirementCheck, "text" | "values">): string {
  return t(
    text,
    ...values.map(({ kind, value }) =>
      kind === "money" ? formatMoney(t, Number(value), "EUR") : kind === "date" ? formatDate(t, value) : t(value),
    ),
  );
}

function risks(t: T, tender: TenderDetail, now: string): Line[] {
  const list: Line[] = [];
  const add = (status: Status, text: string, clause?: Clause) => list.push({ status, text, clause });
  for (const fact of tender.facts.filter(isOpenConflict)) {
    add("fail", t("{0}: the documents and the official notice do not agree", t(fact.title)), fact);
  }
  const days = daysLeft(tender.deadline_at || tender.deadline, now);
  if (days !== null && days < 0) add("fail", t("The deadline has passed"));
  else if (days !== null && days <= 7) add("fail", t("Little time: {0}", leftText(t, days).toLowerCase()));
  const moves = tender.history.length - 1;
  if (moves > 0)
    add(
      "review",
      moves === 1
        ? t("The deadline moved once, so it can move again")
        : t("The deadline moved {0} times, so it can move again", moves),
    );
  if (!tender.document_count) {
    add("unknown", t("No buyer documents are saved, so requirements and penalties are not known"));
  } else if (tender.unread_documents) {
    add("review", t("{0} not read yet, so rules can be missing here", countOf(t, tender.unread_documents, "document")));
  }
  if (tender.guarantee.length) add("review", t("A bid guarantee is asked for. The notice says how much"));
  const seen = new Set<string>();
  for (const clause of tender.penalties) {
    const text = `${t(clause.title)}: ${t(clause.detail)}`;
    if (wrong(clause) || seen.has(text)) continue;
    seen.add(text);
    add("review", text, clause);
  }
  return list;
}
