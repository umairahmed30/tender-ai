import { parseAmount } from "./company";
import { formatDate } from "./format";
import type { LabelLink } from "./types";

interface Field {
  name: string;
  question: string;
  /** Italian words that usually stand next to the answer. */
  words: string;
  /** Kinds of answer that can replace a wrong one. */
  forms: Form[];
  hint?: string;
}

export type Form =
  "amount" | "times" | "contracts" | "penalty" | "percent" | "date" | "cpv" | "duration" | "stated" | "none" | "absent";

export const FORMS: Record<Form, { name: string; example?: string }> = {
  amount: { name: "An amount in euros", example: "1.800.000,00" },
  times: { name: "A share or multiple of the contract value", example: "2 for twice, 0.5 for half" },
  contracts: { name: "A number of contracts", example: "2" },
  penalty: { name: "A penalty", example: "1‰, 0.5% or €250" },
  percent: { name: "A percentage", example: "10" },
  date: { name: "A date and time", example: "2027-01-28 09:00" },
  cpv: { name: "A CPV code", example: "33190000-8" },
  duration: { name: "A duration", example: "36 mesi" },
  stated: { name: "There is a rule, but without a figure" },
  none: { name: "The document says that nothing is required" },
  absent: { name: "The documents say nothing about it" },
};

const LOTS = "When every lot has its own amount, any one of them is correct.";

export const FIELDS: Record<string, Field> = {
  turnover: {
    name: "Minimum turnover",
    question: "How much turnover must the company have?",
    words: "fatturato, volume d'affari",
    forms: ["amount", "times", "stated", "none", "absent"],
    hint: LOTS,
  },
  similar_work: {
    name: "Similar past contracts",
    question: "Which similar past work must the company show?",
    words: "servizi analoghi, forniture analoghe",
    forms: ["amount", "contracts", "times", "stated", "none", "absent"],
    hint: LOTS,
  },
  penalty_rate: {
    name: "Penalty for delays",
    question: "What does each day of delay cost?",
    words: "penale, penali, giorno di ritardo",
    forms: ["penalty", "stated", "absent"],
    hint: "When there are several penalties, the main one for delays counts.",
  },
  penalty_cap: {
    name: "Limit on penalties",
    question: "What is the highest total of all penalties?",
    words: "penali, non superiore al 10%",
    forms: ["percent", "stated", "absent"],
  },
  deadline: {
    name: "Deadline for offers",
    question: "Until when can offers be sent?",
    words: "termine, scadenza, entro le ore",
    forms: ["date", "absent"],
  },
  contract_value: {
    name: "Contract value",
    question: "What is the total estimated value?",
    words: "valore stimato, base d'asta, importo complessivo",
    forms: ["amount", "absent"],
  },
  cpv: { name: "CPV code", question: "Which CPV code is printed?", words: "CPV", forms: ["cpv", "absent"] },
  duration: {
    name: "Duration",
    question: "How long does the contract last?",
    words: "durata",
    forms: ["duration", "absent"],
  },
  guarantee: {
    name: "Bid guarantee",
    question: "How many percent is the bid guarantee?",
    words: "garanzia provvisoria, cauzione provvisoria",
    forms: ["percent", "absent"],
  },
};

export const SET_NAMES: Record<string, string> = {
  unseen: "Never used for the rules (1)",
  new: "Never used for the rules (2)",
  fresh: "Never used for the rules (3)",
  heldout: "Held-out tenders",
  tune: "Used to write the rules",
};

export const labelAddress = ({ set, tender_id, field }: LabelLink) =>
  `/labels/${[set, tender_id, field].map(encodeURIComponent).join("/")}`;

const euros = (text: string) => `€${Number(text).toLocaleString("en-US", { maximumFractionDigits: 2 })}`;

function describePart(field: string, value: string): string {
  if (value === "stated") return "There is a rule, but without a figure to compare";
  if (value === "none") return "The document says that nothing is required";
  if (value.startsWith("x")) {
    const times = Number(value.slice(1));
    if (times === 1) return "Equal to the contract value";
    return times < 1
      ? `${Number((times * 100).toFixed(2))}% of the contract value`
      : `${times} times the contract value`;
  }
  if (value.endsWith("contracts")) return value === "1 contracts" ? "1 contract" : value;
  if (field === "deadline") return formatDate(value);
  return /^\d+(\.\d+)?$/.test(value) && field !== "cpv" ? euros(value) : value;
}

/** Say a label in plain words. */
export function describeLabel(field: string, value: string | null): string {
  if (value === null) return "Not mentioned in the documents";
  const [first = "", ...others] = value.split(" or ").map((part) => describePart(field, part));
  return [first, ...others.map((part) => part.charAt(0).toLowerCase() + part.slice(1))].join(" or ");
}

/** Turn what the person typed into the form used in the label files. Returns null when it is not clear. */
export function readAnswer(form: Form, text: string): string | null {
  const clean = text.trim();
  switch (form) {
    case "stated":
    case "none":
      return form;
    case "amount": {
      const amount = parseAmount(clean);
      return amount === null ? null : String(amount);
    }
    case "times": {
      const match = /^x?\s*(\d+(?:[.,]\d{1,2})?)$/i.exec(clean);
      return match ? `x${match[1]!.replace(",", ".")}` : null;
    }
    case "contracts":
      return /^[1-9]\d?$/.test(clean) ? `${clean} contracts` : null;
    case "percent": {
      const match = /^(\d+(?:[.,]\d{1,2})?)\s*%?$/.exec(clean);
      return match ? `${match[1]!.replace(",", ".")}%` : null;
    }
    case "penalty": {
      const rate = /^(\d+(?:[.,]\d{1,2})?)\s*([%‰])$/.exec(clean);
      if (rate) return `${rate[1]!.replace(",", ".")}${rate[2]}`;
      const amount = /€|euro/i.test(clean) ? parseAmount(clean.replace(/euro/i, "")) : null;
      return amount === null ? null : `€${amount}`;
    }
    case "date":
      return /^\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?$/.test(clean) ? clean : null;
    case "cpv":
      return /^\d{8}(-\d)?$/.test(clean) ? clean : null;
    case "duration":
      return /^\d+ (giorni|settimane|mesi|anni)$/i.test(clean) ? clean.toLowerCase() : null;
    default:
      return null;
  }
}
