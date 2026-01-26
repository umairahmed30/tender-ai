import { describe, expect, it } from "vitest";

import {
  activeFilters,
  apiQuery,
  clearLink,
  type Filters,
  listLink,
  readFilters,
  searchName,
  searchQuery,
  waysOut,
} from "@/lib/filters";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const COMPANIES = [
  { id: 4, name: "Rossi" },
  { id: 9, name: "Bianchi" },
];
const read = (address: string, companies = COMPANIES): Filters => {
  const params = new URLSearchParams(address);
  return readFilters((key) => params.get(key) ?? "", companies);
};
const ALL =
  "q=mensa&fits=1&docs=1&closed=1&hidden=1&days=7&region=ITC4&value=large&kind=works&closes=week&source=ted&company=9&sort=fit&view=cards";

describe("the address of the list", () => {
  it("is read and written without a change", () => {
    expect(listLink(read(ALL))).toBe(`/tenders?${ALL}`);
    expect(listLink(read(ALL), 3)).toBe(`/tenders?${ALL}&page=3`);
    expect(listLink(read(""))).toBe("/tenders");
  });

  it("ignores what it does not know", () => {
    expect(listLink(read("region=XX&value=toString&kind=x&closes=2027-02-31&days=99&sort=x&company=77"))).toBe(
      "/tenders",
    );
    // Without a saved company nothing can fit it.
    expect(listLink(read("fits=1&sort=fit", []))).toBe("/tenders");
  });
});

describe("chips", () => {
  it("shows every filter, and each one removes only itself and the page", () => {
    const chips = activeFilters(en, read(`${ALL}&page=5`), COMPANIES);
    expect(chips.map((chip) => chip.label)).toEqual([
      "“mensa”",
      "Lombardia",
      "€1 to 5 million",
      "Works",
      "Closes: next 7 days",
      "Only TED",
      "Fits my company",
      "With buyer documents",
      "Added in the last 7 days",
      "Closed ones included",
      "Only hidden ones",
      "Compared with Bianchi",
    ]);
    const before = new URLSearchParams(ALL);
    for (const { key, href } of chips) {
      const after = new URLSearchParams(href.split("?")[1]);
      expect(after.has(key)).toBe(false);
      expect(after.has("page")).toBe(false);
      expect(after.size).toBe(before.size - 1);
    }
  });

  it("has none for a plain list, and names a single day", () => {
    expect(activeFilters(en, read("sort=value&view=cards"), COMPANIES)).toEqual([]);
    expect(activeFilters(en, read("closes=2027-01-11"), COMPANIES)[0]!.label).toBe("Closes: 11 Jan 2027");
    expect(activeFilters(en, read("region=none"), COMPANIES)[0]!.label).toBe("Region not stated");
  });

  it("clears all of them but keeps the order and the view", () => {
    expect(clearLink(read(ALL))).toBe("/tenders?sort=fit&view=cards");
  });
});

it("offers ways out of an empty list that keep the other filters", () => {
  const ways = waysOut(en, read("region=ITC4&closes=today&q=mensa"));
  expect(ways.map((way) => way.text)).toEqual([
    "Any closing date",
    "All of Italy",
    "Include closed tenders",
    "Without the search words",
  ]);
  expect(ways[1]!.href).toBe("/tenders?q=mensa&closes=today");
  expect(ways[2]!.href).toBe("/tenders?q=mensa&closed=1&region=ITC4&closes=today");
  expect(waysOut(en, read("closed=1"))).toEqual([]);
});

it("asks the API for the same things", () => {
  const query = apiQuery(read(ALL), 9, "2026-12-30 14:00");
  expect(Object.fromEntries(query)).toEqual({
    sort: "fit",
    q: "mensa",
    with_documents: "true",
    hidden: "only",
    added_since: "2026-12-24",
    source: "ted",
    region: "ITC4",
    kind: "works",
    min_value: "1000000",
    max_value: "5000000",
    closes_from: "2026-12-30",
    closes_until: "2027-01-06",
    company: "9",
    fitting: "true",
  });
  expect(apiQuery(read(""), 4).get("open_only")).toBe("true");
  expect(apiQuery(read(""), 4).get("hidden")).toBe("without");
});

it("keeps a search without its page and view, and names it", () => {
  const filters = read("q=mensa&region=ITC4&sort=value&view=cards&page=3");
  expect(searchQuery(filters)).toBe("q=mensa&region=ITC4&sort=value");
  expect(searchName(activeFilters(en, filters, COMPANIES))).toBe("“mensa”, Lombardia");
  expect(searchQuery(read("sort=value&view=cards"))).toBe("");
});
