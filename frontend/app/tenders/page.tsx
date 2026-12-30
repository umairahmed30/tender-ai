import { Download, LayoutGrid, Rows3 } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { useT } from "#i18n";
import { FilterChips } from "@/components/tenders/filter-chips";
import { FilterForm } from "@/components/tenders/filters";
import { Ledger } from "@/components/ui/ledger";
import { LoadProblem } from "@/components/ui/load-problem";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { HideButton } from "@/components/tenders/hide-button";
import { ProgressMarks } from "@/components/tenders/progress-marks";
import { SavedSearches } from "@/components/tenders/saved-searches";
import { TenderRow } from "@/components/tenders/tender-row";
import { TenderTile } from "@/components/tenders/tender-tile";
import { attempt, getCompanies, getSearches, getTenders } from "@/lib/api";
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
import { formatCount } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";
import { regionNames, splitTitle } from "@/lib/titles";
import type { TenderSummary } from "@/lib/types";

export const generateMetadata = pageTitle("Tenders");

const PER_PAGE = 20;

/** The list of tenders. All filters stand in the address, so a search can be saved and shared. */
export default async function TendersPage({ searchParams }: PageProps<"/tenders">) {
  const t = await getT();
  const params = await searchParams;
  const read = (key: string) => {
    const value = params[key];
    return (Array.isArray(value) ? value[0] : value) ?? "";
  };
  // The list also works when the companies cannot be read.
  const [saved, kept] = await Promise.all([attempt(getCompanies()), attempt(getSearches())]);
  const companies = "data" in saved ? saved.data.map(({ id, name }) => ({ id, name })) : [];
  const filters = readFilters(read, companies);
  const company = filters.company ?? companies[0]?.id ?? null;
  const page = /^[1-9]\d{0,5}$/.test(read("page")) ? Number(read("page")) : 1;

  const query = apiQuery(filters, company);
  query.set("limit", String(PER_PAGE));
  query.set("offset", String((page - 1) * PER_PAGE));
  const result = await attempt(getTenders(query));
  const chips = activeFilters(t, filters, companies);

  return (
    <div className="page">
      <h1>{t("Tenders")}</h1>
      <SavedSearches
        key={searchQuery(filters)}
        searches={"data" in kept ? kept.data : []}
        query={searchQuery(filters)}
        name={searchName(chips)}
      />
      {/* A new key sets the form back to the address, for example after a chip was removed. */}
      <FilterForm key={listLink(filters)} filters={filters} companies={companies} active={chips.length} />
      <FilterChips chips={chips} clear={clearLink(filters)} />
      {"error" in result ? (
        <LoadProblem title={t("Tenders are not available")} message={result.error.message} />
      ) : (
        <Results {...result.data} page={page} filters={filters} />
      )}
    </div>
  );
}

function Results({
  items,
  total,
  page,
  filters,
}: Awaited<ReturnType<typeof getTenders>> & { page: number; filters: Filters }) {
  const t = useT();
  const { cards } = filters;
  const pageLink = (number: number, asCards = cards) => listLink({ ...filters, cards: asCards }, number);
  const pages = Math.max(1, Math.ceil(total / PER_PAGE));
  if (!total) return <NothingFound filters={filters} />;
  if (!items.length) {
    return (
      <Problem title={t("This page does not exist")}>
        <Link href={pageLink(1)}>{t("Go to the first page")}</Link>
      </Problem>
    );
  }
  const start = (page - 1) * PER_PAGE + 1;
  const ids = items
    .filter((tender) => tender.document_count)
    .map((tender) => tender.tender_id)
    .join(",");
  const extras = (tender: TenderSummary) => ({
    marks: tender.document_count > 0 && (
      <Suspense>
        <ProgressMarks id={tender.tender_id} ids={ids} />
      </Suspense>
    ),
    // One that somebody follows is always shown, so there is nothing to hide.
    action: !tender.bid_status && (
      <HideButton id={tender.tender_id} name={splitTitle(tender.title, tender.buyer).name} hidden={tender.hidden} />
    ),
  });
  return (
    <>
      <div className="result-head">
        <p role="status">
          <strong>{formatCount(t, total)}</strong> {total === 1 ? t("tender") : t("tenders")}
          {total > PER_PAGE &&
            t(", showing {0} to {1}", formatCount(t, start), formatCount(t, start + items.length - 1))}
        </p>
        <a className="button download" href={`/api/export?${listLink(filters).split("?")[1] ?? ""}`} download>
          <Download aria-hidden="true" />
          {t("Download CSV")}
        </a>
        <Segmented
          label={t("View")}
          options={[
            { href: pageLink(page, false), name: t("List"), on: !cards, icon: Rows3 },
            { href: pageLink(page, true), name: t("Cards"), on: cards, icon: LayoutGrid },
          ]}
        />
      </div>
      {cards ? (
        <div className="tiles">
          {items.map((tender) => (
            <TenderTile key={tender.tender_id} tender={tender} {...extras(tender)} />
          ))}
        </div>
      ) : (
        <Ledger>
          {items.map((tender) => (
            <TenderRow
              key={tender.tender_id}
              id={tender.tender_id}
              title={tender.title}
              buyer={tender.buyer}
              deadline={tender.deadline_at || tender.deadline}
              value={tender.estimated_value}
              currency={tender.currency}
              documents={tender.document_count}
              addedAt={tender.added_at}
              bidStatus={tender.bid_status}
              moved={tender.deadline_changes > 0}
              fit={tender.fit}
              kind={tender.kind}
              region={regionNames(t, tender.place_of_performance)}
              {...extras(tender)}
            />
          ))}
        </Ledger>
      )}
      <nav className="pager" aria-label={t("Pages")}>
        {page > 1 ? (
          <Link className="button" href={pageLink(page - 1)}>
            {t("Previous")}
          </Link>
        ) : (
          <span />
        )}
        <span className="page-label">{t("Page {0} of {1}", page, pages)}</span>
        {page < pages ? (
          <Link className="button" href={pageLink(page + 1)}>
            {t("Next")}
          </Link>
        ) : (
          <span />
        )}
      </nav>
    </>
  );
}

/** Say what could be changed to find something, each as one click. */
function NothingFound({ filters }: { filters: Filters }) {
  const t = useT();
  const ways = waysOut(t, filters);
  const filtered = listLink(filters) !== clearLink(filters);
  return (
    <Problem title={t("No tenders found")}>
      {filtered ? t("No tender matches all of this. Try one of these:") : t("No open tender is saved.")}
      <span className="problem-actions">
        {ways.map(({ text, href }) => (
          <Link key={text} href={href} className="button">
            {text}
          </Link>
        ))}
        {ways.length > 2 && (
          <Link href={clearLink(filters)} className="button primary">
            {t("Clear all filters")}
          </Link>
        )}
        {!filtered && (
          <Link href="/updates" className="button primary">
            {t("Go to the update")}
          </Link>
        )}
      </span>
    </Problem>
  );
}
