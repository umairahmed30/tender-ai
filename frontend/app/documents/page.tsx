import Link from "next/link";

import { MissingRow } from "@/components/tenders/missing-row";
import { LoadProblem } from "@/components/ui/load-problem";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { attempt, getMissing } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";

export const generateMetadata = pageTitle("Files to add");

const PER_PAGE = 20;

/** Open tenders without documents, with the reason and the page to visit by hand. */
export default async function MissingPage({ searchParams }: PageProps<"/documents">) {
  const t = await getT();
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
  if ("error" in result) return <LoadProblem title={t("This list is not available")} message={result.error.message} />;
  const { items, total, counts } = result.data;
  const pages = Math.max(1, Math.ceil(total / PER_PAGE));

  return (
    <div className="page">
      <div className="page-head">
        <h1>{t("Files to add")}</h1>
        <Segmented
          label={t("Which tenders")}
          options={[
            { href: link(1, false), name: t("Need you ({0})", formatCount(t, counts.person)), on: !waiting },
            { href: link(1, true), name: t("Next update ({0})", formatCount(t, counts.update)), on: waiting },
          ]}
        />
      </div>
      <p className="lead">
        {waiting
          ? t("Open tenders without documents that the next update tries by itself. You can also add the files now.")
          : t(
              "Open tenders whose documents the tool cannot get. Open the buyer page, download the files and drop them on the row. Your bids come first, then the closest deadline.",
            )}
      </p>
      {!items.length ? (
        <Problem title={total ? t("This page does not exist") : t("Nothing to add")}>
          {total ? <Link href={link(1)}>{t("Go to the first page")}</Link> : t("No open tender is waiting here.")}
        </Problem>
      ) : (
        <div className="panel ledger">
          {items.map((item) => (
            <MissingRow key={item.tender_id} item={item} />
          ))}
        </div>
      )}
      {pages > 1 && items.length > 0 && (
        <nav className="pager" aria-label={t("Pages")}>
          {page > 1 ? (
            <Link className="button" href={link(page - 1)}>
              {t("Previous")}
            </Link>
          ) : (
            <span />
          )}
          <span className="page-label">{t("Page {0} of {1}", page, pages)}</span>
          {page < pages ? (
            <Link className="button" href={link(page + 1)}>
              {t("Next")}
            </Link>
          ) : (
            <span />
          )}
        </nav>
      )}
    </div>
  );
}
