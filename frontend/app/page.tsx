import { LayoutGrid, Rows3 } from "lucide-react";
import Link from "next/link";

import { Filters } from "@/components/tenders/filters";
import { Ledger } from "@/components/ui/ledger";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { TenderRow } from "@/components/tenders/tender-row";
import { TenderTile } from "@/components/tenders/tender-tile";
import { attempt, getTenders } from "@/lib/api";
import { daysAgo, formatCount } from "@/lib/format";
import { SOURCES } from "@/lib/source";
import { regionNames } from "@/lib/titles";

const PER_PAGE = 20;
const SORTS = ["deadline", "value", "published"];

export default async function TendersPage({ searchParams }: PageProps<"/">) {
  const params = await searchParams;
  const read = (key: string) => {
    const value = params[key];
    return (Array.isArray(value) ? value[0] : value) ?? "";
  };
  const q = read("q").trim().slice(0, 200);
  const closed = read("closed") === "1";
  const docs = read("docs") === "1";
  const days = /^([1-9]|[12]\d|30)$/.test(read("days")) ? Number(read("days")) : 0;
  const sort = SORTS.includes(read("sort")) ? read("sort") : "deadline";
  const source = Object.hasOwn(SOURCES, read("source")) ? read("source") : "";
  const cards = read("view") === "cards";
  const page = /^[1-9]\d{0,5}$/.test(read("page")) ? Number(read("page")) : 1;

  const query = new URLSearchParams({ sort, limit: String(PER_PAGE), offset: String((page - 1) * PER_PAGE) });
  if (q) query.set("q", q);
  if (!closed) query.set("open_only", "true");
  if (docs) query.set("with_documents", "true");
  if (source) query.set("source", source);
  if (days) query.set("added_since", daysAgo(days));
  const result = await attempt(getTenders(query));

  const pageLink = (number: number, asCards = cards) => {
    const link = new URLSearchParams();
    if (q) link.set("q", q);
    if (docs) link.set("docs", "1");
    if (closed) link.set("closed", "1");
    if (days) link.set("days", String(days));
    if (source) link.set("source", source);
    if (sort !== "deadline") link.set("sort", sort);
    if (asCards) link.set("view", "cards");
    if (number > 1) link.set("page", String(number));
    return link.size ? `/?${link}` : "/";
  };

  return (
    <div className="page">
      <h1>Italian public tenders</h1>
      <Filters
        key={`${q}|${closed}|${docs}|${days}|${sort}|${source}|${cards}`}
        {...{ q, closed, docs, days, sort, source, cards }}
      />
      {"error" in result ? (
        <Problem title="Tenders are not available">{result.error.message}</Problem>
      ) : (
        <Results {...result.data} page={page} cards={cards} pageLink={pageLink} />
      )}
    </div>
  );
}

function Results({
  items,
  total,
  page,
  cards,
  pageLink,
}: Awaited<ReturnType<typeof getTenders>> & {
  page: number;
  cards: boolean;
  pageLink: (page: number, asCards?: boolean) => string;
}) {
  const pages = Math.max(1, Math.ceil(total / PER_PAGE));
  if (!total) return <Problem title="No tenders found">Try other words, or include closed tenders.</Problem>;
  if (!items.length) {
    return (
      <Problem title="This page does not exist">
        <Link href={pageLink(1)}>Go to the first page</Link>
      </Problem>
    );
  }
  const start = (page - 1) * PER_PAGE + 1;
  return (
    <>
      <div className="result-head">
        <p role="status">
          <strong>{formatCount(total)}</strong> {total === 1 ? "tender" : "tenders"}
          {total > PER_PAGE && `, showing ${formatCount(start)} to ${formatCount(start + items.length - 1)}`}
        </p>
        <Segmented
          label="View"
          options={[
            { href: pageLink(page, false), name: "List", on: !cards, icon: Rows3 },
            { href: pageLink(page, true), name: "Cards", on: cards, icon: LayoutGrid },
          ]}
        />
      </div>
      {cards ? (
        <div className="tiles">
          {items.map((tender) => (
            <TenderTile key={tender.tender_id} tender={tender} />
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
              region={regionNames(tender.place_of_performance)}
            />
          ))}
        </Ledger>
      )}
      <nav className="pager" aria-label="Pages">
        {page > 1 ? (
          <Link className="button" href={pageLink(page - 1)}>
            Previous
          </Link>
        ) : (
          <span />
        )}
        <span className="page-label">
          Page {page} of {pages}
        </span>
        {page < pages ? (
          <Link className="button" href={pageLink(page + 1)}>
            Next
          </Link>
        ) : (
          <span />
        )}
      </nav>
    </>
  );
}
