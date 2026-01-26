import { closingDays, daysAgo, formatDate, romeNow } from "./format";
import type { T } from "./i18n/translate";
import { CLOSES, KINDS, VALUES } from "./ranges";
import { SOURCES } from "./source";
import { REGIONS } from "./titles";

/** What the address of the tender list says. Empty text, false and 0 mean: not filtered. */
export interface Filters {
  q: string;
  region: string;
  value: string;
  kind: string;
  closes: string;
  source: string;
  fits: boolean;
  docs: boolean;
  days: number;
  closed: boolean;
  /** Show only what a person has hidden. */
  hidden: boolean;
  /** Only set when it is not the first saved company. */
  company: number | null;
  sort: string;
  cards: boolean;
}

export type FilterKey = Exclude<keyof Filters, "sort" | "cards">;

const NONE: Pick<Filters, FilterKey> = {
  q: "",
  region: "",
  value: "",
  kind: "",
  closes: "",
  source: "",
  fits: false,
  docs: false,
  days: 0,
  closed: false,
  hidden: false,
  company: null,
};
const SORTS = ["deadline", "value", "published"];

/** Read the filters from an address. Anything unknown is ignored. */
export function readFilters(read: (key: string) => string, companies: { id: number }[]): Filters {
  const known = (key: string, choices: object) => (Object.hasOwn(choices, read(key)) ? read(key) : "");
  const other = companies.slice(1).find(({ id }) => String(id) === read("company"));
  const hasCompany = companies.length > 0;
  return {
    q: read("q").trim().slice(0, 200),
    region: read("region") === "none" ? "none" : known("region", REGIONS),
    value: known("value", VALUES),
    kind: known("kind", KINDS),
    closes: closingDays(read("closes")) ? read("closes") : "",
    source: known("source", SOURCES),
    fits: hasCompany && read("fits") === "1",
    docs: read("docs") === "1",
    days: /^([1-9]|[12]\d|30)$/.test(read("days")) ? Number(read("days")) : 0,
    closed: read("closed") === "1",
    hidden: read("hidden") === "1",
    company: other?.id ?? null,
    sort: SORTS.includes(read("sort")) || (hasCompany && read("sort") === "fit") ? read("sort") : "deadline",
    cards: read("view") === "cards",
  };
}

/** The address of a list with these filters. */
export function listLink(filters: Filters, page = 1): string {
  const link = new URLSearchParams();
  if (filters.q) link.set("q", filters.q);
  for (const key of ["fits", "docs", "closed", "hidden"] as const) if (filters[key]) link.set(key, "1");
  if (filters.days) link.set("days", String(filters.days));
  for (const key of ["region", "value", "kind", "closes", "source"] as const) {
    if (filters[key]) link.set(key, filters[key]);
  }
  if (filters.company !== null) link.set("company", String(filters.company));
  if (filters.sort !== "deadline") link.set("sort", filters.sort);
  if (filters.cards) link.set("view", "cards");
  if (page > 1) link.set("page", String(page));
  return link.size ? `/tenders?${link}` : "/tenders";
}

/** What to ask the Python API for. */
export function apiQuery(filters: Filters, company: number | null, now = romeNow()): URLSearchParams {
  const query = new URLSearchParams({ sort: filters.sort });
  if (filters.q) query.set("q", filters.q);
  if (!filters.closed) query.set("open_only", "true");
  if (filters.docs) query.set("with_documents", "true");
  query.set("hidden", filters.hidden ? "only" : "without");
  if (filters.days) query.set("added_since", daysAgo(filters.days, now));
  for (const key of ["source", "region", "kind"] as const) if (filters[key]) query.set(key, filters[key]);
  const { from, below } = VALUES[filters.value] ?? {};
  if (from) query.set("min_value", String(from));
  if (below) query.set("max_value", String(below));
  const closing = closingDays(filters.closes, now);
  if (closing) {
    query.set("closes_from", closing[0]);
    query.set("closes_until", closing[1]);
  }
  if (company !== null) query.set("company", String(company));
  if (filters.fits) query.set("fitting", "true");
  return query;
}

export interface Chip {
  key: FilterKey;
  label: string;
  /** The same list without this one filter, from its first page. */
  href: string;
}

const without = (filters: Filters, key: FilterKey) => listLink({ ...filters, [key]: NONE[key] });

/** One chip for each filter that is on. */
export function activeFilters(t: T, filters: Filters, companies: { id: number; name: string }[]): Chip[] {
  const name = companies.find(({ id }) => id === filters.company)?.name;
  const labels: Record<FilterKey, string | false | undefined> = {
    q: filters.q && `“${filters.q}”`,
    region: filters.region && (filters.region === "none" ? t("Region not stated") : REGIONS[filters.region]),
    value: filters.value && t(VALUES[filters.value]!.name),
    kind: filters.kind && t(KINDS[filters.kind as keyof typeof KINDS]),
    closes:
      filters.closes &&
      t(
        "Closes: {0}",
        CLOSES[filters.closes] ? t(CLOSES[filters.closes]!).toLowerCase() : formatDate(t, filters.closes),
      ),
    source: filters.source && t(`Only ${SOURCES[filters.source as keyof typeof SOURCES]}`),
    fits: filters.fits && t("Fits my company"),
    docs: filters.docs && t("With buyer documents"),
    days: filters.days > 0 && (filters.days === 1 ? t("Added today") : t("Added in the last {0} days", filters.days)),
    closed: filters.closed && t("Closed ones included"),
    hidden: filters.hidden && t("Only hidden ones"),
    company: name && t("Compared with {0}", name),
  };
  return (Object.keys(NONE) as FilterKey[]).flatMap((key) => {
    const label = labels[key];
    return label ? [{ key, label, href: without(filters, key) }] : [];
  });
}

/** The list without any filter. The order and the view stay. */
export const clearLink = (filters: Filters) => listLink({ ...filters, ...NONE });

/** What could bring results when there are none, the most helpful first. */
export function waysOut(t: T, filters: Filters): { text: string; href: string }[] {
  const ways: { text: string; href: string }[] = [];
  const add = (key: FilterKey, text: string) => {
    if (filters[key]) ways.push({ text: t(text), href: without(filters, key) });
  };
  add("closes", "Any closing date");
  add("days", "Also tenders added earlier");
  add("region", "All of Italy");
  add("value", "Any value");
  add("kind", "All kinds of contract");
  add("fits", "Also tenders that do not fit my company");
  add("docs", "Also tenders without documents");
  add("source", "TED and ANAC");
  add("hidden", "Tenders that are not hidden");
  if (!filters.closed) ways.push({ text: t("Include closed tenders"), href: listLink({ ...filters, closed: true }) });
  add("q", "Without the search words");
  return ways;
}

/** The part of the address to keep for a saved search, or "" when nothing is filtered. */
export function searchQuery(filters: Filters): string {
  if (listLink(filters) === clearLink(filters)) return "";
  return listLink({ ...filters, cards: false }).split("?")[1] ?? "";
}

/** A first name for a search, made from its filters. */
export const searchName = (chips: Chip[]) =>
  chips
    .map((chip) => chip.label)
    .join(", ")
    .slice(0, 80);
