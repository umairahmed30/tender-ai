import type { Metadata } from "next";
import Link from "next/link";

import { MissingRow } from "@/components/tenders/missing-row";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { attempt, getMissing } from "@/lib/api";
import { formatCount } from "@/lib/format";

export const metadata: Metadata = { title: "Files to add" };

const PER_PAGE = 20;

export default async function MissingPage({ searchParams }: PageProps<"/documents">) {
  const params = await searchParams;
  const waiting = params.show === "update";
  const page = /^[1-9]\d{0,4}$/.test(String(params.page)) ? Number(params.page) : 1;
  const link = (number: number, later = waiting) => {
    const query = new URLSearchParams();
    if (later) query.set("show", "update");
    if (number > 1) query.set("page", String(number));
    return query.size ? `/documents?${query}` : "/documents";
  };

  const result = await attempt(
    getMissing(
      new URLSearchParams({
        group: waiting ? "update" : "person",
        limit: String(PER_PAGE),
        offset: String((page - 1) * PER_PAGE),
      }),
    ),
  );
  if ("error" in result) return <Problem title="This list is not available">{result.error.message}</Problem>;
  const { items, total, counts } = result.data;
  const pages = Math.max(1, Math.ceil(total / PER_PAGE));

  return (
    <div className="page">
      <div className="page-head">
        <h1>Files to add</h1>
        <Segmented
          label="Which tenders"
          options={[
            { href: link(1, false), name: `Need you (${formatCount(counts.person)})`, on: !waiting },
            { href: link(1, true), name: `Next update (${formatCount(counts.update)})`, on: waiting },
          ]}
        />
      </div>
      <p className="lead">
        {waiting
          ? "Open tenders without documents that the next update tries by itself. You can also add the files now."
          : "Open tenders whose documents the tool cannot get. Open the buyer page, download the files and drop them on the row. Your bids come first, then the closest deadline."}
      </p>
      {!items.length ? (
        <Problem title={total ? "This page does not exist" : "Nothing to add"}>
          {total ? <Link href={link(1)}>Go to the first page</Link> : "No open tender is waiting here."}
        </Problem>
      ) : (
        <div className="panel ledger">
          {items.map((item) => (
            <MissingRow key={item.tender_id} item={item} />
          ))}
        </div>
      )}
      {pages > 1 && items.length > 0 && (
        <nav className="pager" aria-label="Pages">
          {page > 1 ? (
            <Link className="button" href={link(page - 1)}>
              Previous
            </Link>
          ) : (
            <span />
          )}
          <span className="page-label">
            Page {page} of {pages}
          </span>
          {page < pages ? (
            <Link className="button" href={link(page + 1)}>
              Next
            </Link>
          ) : (
            <span />
          )}
        </nav>
      )}
    </div>
  );
}
