import { Crosshair, ExternalLink, ListTodo, TriangleAlert } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { DownloadCheck, NeedTask } from "@/components/bids/bid-check-actions";
import { describeRecord } from "@/components/tenders/company-check";
import { TenderProblem } from "@/components/tenders/tender-problem";
import { Card } from "@/components/ui/card";
import { Point } from "@/components/ui/point";
import { PrintButton } from "@/components/ui/print-button";
import { Problem } from "@/components/ui/problem";
import { attempt, getBidCheck, getCompanies } from "@/lib/api";
import { NEED_MARKS, NEED_STATUS, needGroups } from "@/lib/bid-check";
import { pageLink } from "@/lib/checks";
import { romeNow } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";
import { checkText } from "@/lib/summary";
import { loadTender } from "@/lib/tender";
import { splitTitle } from "@/lib/titles";
import type { BidNeed, BidProblem, NeedStatus } from "@/lib/types";

export const generateMetadata = pageTitle("Bid check");

/** What the bid still needs, and what does not fit together. */
export default async function BidCheckPage({ params }: PageProps<"/tenders/[id]/check">) {
  const t = await getT();
  const result = await loadTender(params);
  if ("error" in result) return <TenderProblem message={result.error.message} />;
  const tender = result.data;
  const companies = await attempt(getCompanies());
  const company = "data" in companies ? companies.data[0] : undefined;
  const loaded = await attempt(getBidCheck(tender.tender_id, company?.id));
  if ("error" in loaded) return <Problem title={t("The bid check did not load")}>{loaded.error.message}</Problem>;
  const check = loaded.data;
  const base = `/tenders/${encodeURIComponent(tender.tender_id)}`;
  return (
    <div className="bid-check">
      <header className="detail-head">
        <h1>{t("Bid check")}</h1>
        <p lang="it">{splitTitle(tender.title, tender.buyer).name}</p>
        <div className="detail-actions">
          <DownloadCheck id={tender.tender_id} check={check} now={romeNow()} />
          <PrintButton />
        </div>
      </header>
      <p className="check-warning" role="note">
        <strong>{t(check.warning)}</strong>
      </p>
      <ul className="check-counts">
        {(["missing", "review", "satisfied"] as NeedStatus[]).map((status) => (
          <li key={status} className={`count-${status}`}>
            <strong>{check.counts[status]}</strong> {t(NEED_STATUS[status])}
          </li>
        ))}
      </ul>
      {!company && (
        <p className="hint">
          {t("Requirements are compared with your company data once you save a company.")}{" "}
          <Link href="/company">{t("My company")}</Link>
        </p>
      )}
      {!tender.bid && (
        <p className="hint">
          {t("To tick things off, follow this tender first.")} <Link href={base}>{t("Overview")}</Link>
        </p>
      )}
      <Card title={t("Does not fit together")} icon={TriangleAlert}>
        {check.problems.length ? (
          <ul className="needs">
            {check.problems.map((problem, index) => (
              <Point key={index} status="review">
                <strong>{checkText(t, problem)}</strong> <Source base={base} item={problem} />
              </Point>
            ))}
          </ul>
        ) : (
          <p className="hint">{t("Nothing was found. That does not mean that everything is right.")}</p>
        )}
      </Card>
      <Card title={t("What the bid needs")} icon={ListTodo}>
        <p className="hint">{t("Found automatically, so some may be missing. Read the page, then mark each one.")}</p>
        {needGroups(check.items).map(({ title, items }) => (
          <section key={title}>
            <h3 className="eyebrow">
              {t(title)} <span>{items.length}</span>
            </h3>
            <ul className="needs">
              {items.map((item, index) => (
                <Need
                  key={`${item.title}-${index}`}
                  item={item}
                  base={base}
                  id={tender.tender_id}
                  follows={!!tender.bid}
                />
              ))}
            </ul>
          </section>
        ))}
      </Card>
    </div>
  );
}

function Need({ item, base, id, follows }: { item: BidNeed; base: string; id: string; follows: boolean }) {
  const t = useT();
  return (
    <Point status={NEED_MARKS[item.status]} word={NEED_STATUS[item.status]}>
      <strong>{t(item.title)}</strong>
      {item.asks && `: ${t(item.asks)}`}
      <span className={`need-status count-${item.status}`}>{t(NEED_STATUS[item.status])}</span>
      <p>{checkText(t, item)}.</p>
      <p className="rule-source">
        <Source base={base} item={item} />
      </p>
      {item.records.length > 0 && (
        <p className="rule-source">
          <span>{t("In your company data")}</span>{" "}
          {item.records
            .slice(0, 3)
            .map((record) => describeRecord(t, record))
            .join("; ")}
        </p>
      )}
      {follows && <NeedTask id={id} need={item} />}
    </Point>
  );
}

function Source({ item, base }: { item: BidNeed | BidProblem; base: string }) {
  const t = useT();
  const { source, notice_url: notice, key } = item;
  const section = "section" in item ? item.section : "";
  return (
    <>
      {source && (
        <>
          <q lang="it">{source.excerpt.length > 180 ? `${source.excerpt.slice(0, 180)}…` : source.excerpt}</q>{" "}
          <Link href={key ? `${base}/requirements?r=${key}` : pageLink(base, source)} className="cite">
            <Crosshair aria-hidden="true" />
            <span>{source.document}</span> {t("p. {0}", source.page)}
          </Link>{" "}
        </>
      )}
      {notice && (
        <a href={notice} className="cite">
          <ExternalLink aria-hidden="true" />
          {t("Official notice")}
        </a>
      )}
      {!source && section && (
        <Link href={`${base}/${section}`}>{section === "files" ? t("Go to the files") : t("Requirements")}</Link>
      )}
    </>
  );
}
