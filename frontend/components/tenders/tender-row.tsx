import Link from "next/link";

import { useT } from "#i18n";
import { FitTag } from "@/components/tenders/fit-tag";
import { KindTag } from "@/components/tenders/kind-tag";
import { MovedTag } from "@/components/tenders/moved-tag";
import { NoticeId } from "@/components/tenders/notice-id";
import { Due } from "@/components/ui/due";
import { documentCount, formatMoney, isNew } from "@/lib/format";
import { LinkPending } from "@/components/ui/link-pending";
import { STATUS_NAMES } from "@/lib/bids";
import { splitTitle, tidyName } from "@/lib/titles";
import type { BidStatus, Fit, Kind } from "@/lib/types";

interface Props {
  id: string;
  title: string | null;
  buyer: string | null;
  deadline: string | null;
  value: number | null;
  currency: string | null;
  documents: number;
  addedAt: string | null;
  moved?: boolean;
  bidStatus?: BidStatus | null;
  region?: string;
  fit?: Fit | null;
  kind?: Kind | null;
  /** Conflicts and checks, which may arrive later than the row. */
  marks?: React.ReactNode;
  /** A button beside the number of the notice. */
  action?: React.ReactNode;
  children?: React.ReactNode;
}

/** One line of the ledger: when it closes, what it is, what it is worth. */
export function TenderRow({ id, title, buyer, deadline, value, currency, documents, addedAt, ...rest }: Props) {
  const t = useT();
  const { category, name } = splitTitle(title, buyer);
  return (
    <article className="row">
      <Due value={deadline} />
      <div className="row-main">
        <h3 title={title ?? undefined}>
          <Link href={`/tenders/${encodeURIComponent(id)}`} prefetch={false} lang="it">
            {name}
            <LinkPending />
          </Link>
        </h3>
        <p className="row-buyer">
          {tidyName(buyer ?? "")}
          {rest.region && <span>{rest.region}</span>}
        </p>
        <p className="row-meta">
          <FitTag fit={rest.fit} />
          {rest.bidStatus && <span className={`tag bid-${rest.bidStatus}`}>{t(STATUS_NAMES[rest.bidStatus])}</span>}
          {rest.moved && <MovedTag />}
          {rest.marks}
          <span className="quiet">
            <KindTag kind={rest.kind} />
            {category && <span lang="it">{category}</span>}
            {isNew(addedAt) && <span>{t("New")}</span>}
          </span>
        </p>
        {rest.children}
      </div>
      <div className="row-side">
        <strong className={value ? undefined : "faint"}>{formatMoney(t, value, currency)}</strong>
        <span className={documents ? "has-documents" : undefined}>{documentCount(t, documents)}</span>
        <span className="row-tools">
          <NoticeId id={id} />
          {rest.action}
        </span>
      </div>
    </article>
  );
}
