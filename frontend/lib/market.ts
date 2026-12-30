import { formatDate } from "./format";
import type { T } from "./i18n/translate";
import type { Award, Company, MarketOverview } from "./types";

/** The three parts of the market page. */
export const VIEWS = { winners: "Winners and buyers", ending: "Contracts that end", early: "Early notices" } as const;
export type View = keyof typeof VIEWS;

type Query = Record<string, string | string[] | undefined>;
const one = (value: string | string[] | undefined) => (typeof value === "string" ? value : "");

/** What the page shows: the work of the saved company at first, or what a person chose. */
export function readFilter(query: Query, company?: Pick<Company, "id">) {
  const view = one(query.view);
  // "all" says that nothing is left out. Without a choice, the company decides.
  const work = one(query.work) || (company ? "company" : "all");
  return { view: (Object.hasOwn(VIEWS, view) ? view : "winners") as View, work, region: one(query.region) };
}

/** The same choice as the API wants it. */
export function apiQuery(filter: { work: string; region: string }, company?: Pick<Company, "id">): URLSearchParams {
  const query = new URLSearchParams();
  if (filter.work === "company" && company) query.set("company", String(company.id));
  else if (filter.work !== "all" && filter.work !== "company") query.set("work", filter.work);
  if (filter.region) query.set("region", filter.region);
  return query;
}

/** The names of the winners. Private persons are named only on the public notice. */
export function winnerNames(t: T, award: Pick<Award, "winners">): string {
  return award.winners
    .map((offer) => offer.members.map((one) => (one.person ? t("a private person") : one.name)).join(" + "))
    .join(", ");
}

/** Which days are read so far, because older results come with later updates. */
export function describeCovered(t: T, covered: MarketOverview["covered"]): string {
  const names: Record<string, string> = { results: "ANAC", ted: "TED" };
  return Object.entries(covered)
    .filter(([source]) => names[source])
    .map(([source, { since, until }]) =>
      t("{0}: {1} to {2}", names[source]!, formatDate(t, since), formatDate(t, until)),
    )
    .join("; ");
}
