import { STATUS_NAMES } from "./bids";
import { csv } from "./csv";
import { fitText } from "./fit";
import type { T } from "./i18n/translate";
import { KINDS } from "./ranges";
import { SOURCES, sourceOf } from "./source";
import { regionNames, splitTitle, tidyName } from "./titles";
import type { TenderSummary } from "./types";

const HEAD = [
  "Number",
  "From",
  "Title",
  "Buyer",
  "Region",
  "Kind",
  "Category",
  "CPV codes",
  "Estimated value",
  "Currency",
  "Deadline (Italian time)",
  "Published",
  "Documents saved",
  "Fit with your company (automatic)",
  "Your bid",
];

/** The tender list as a CSV file. Dates are written year first, so that a spreadsheet can sort them. */
export function listCsv(t: T, tenders: TenderSummary[]): string {
  return csv([
    HEAD.map((name) => t(name)),
    ...tenders.map((tender) => {
      const { category, name } = splitTitle(tender.title, tender.buyer);
      return [
        tender.tender_id,
        SOURCES[sourceOf(tender.tender_id)],
        name,
        tidyName(tender.buyer ?? ""),
        regionNames(t, tender.place_of_performance),
        tender.kind ? t(KINDS[tender.kind]) : "",
        category,
        tender.cpv_codes.join(" "),
        tender.estimated_value ?? "",
        tender.estimated_value ? (tender.currency ?? "") : "",
        tender.deadline_at || tender.deadline || "",
        tender.publication_date?.slice(0, 10) ?? "",
        tender.document_count,
        fitText(t, tender.fit),
        tender.bid_status ? t(STATUS_NAMES[tender.bid_status]) : "",
      ];
    }),
  ]);
}

/** The day stands in the name, because the list is different tomorrow. */
export const listFileName = (now: string) => `tenders-${now.slice(0, 10)}.csv`;
