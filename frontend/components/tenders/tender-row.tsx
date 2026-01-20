import Link from "next/link";

import { NoticeId } from "@/components/tenders/notice-id";
import { Due } from "@/components/ui/due";
import { documentCount, formatMoney, isNew } from "@/lib/format";
import { STATUS_NAMES } from "@/lib/bids";
import { splitTitle, tidyName } from "@/lib/titles";
import type { BidStatus } from "@/lib/types";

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
  children?: React.ReactNode;
}

/** One line of the ledger: when it closes, what it is, what it is worth. */
export function TenderRow({ id, title, buyer, deadline, value, currency, documents, addedAt, ...rest }: Props) {
  const { category, name } = splitTitle(title, buyer);
  return (
    <article className="row">
      <Due value={deadline} />
      <div className="row-main">
        <h3 title={title ?? undefined}>
          <Link href={`/tenders/${encodeURIComponent(id)}`} prefetch={false} lang="it">
            {name}
          </Link>
        </h3>
        <p className="row-buyer">
          {tidyName(buyer ?? "")}
          {rest.region && <span>{rest.region}</span>}
        </p>
        <p className="row-meta">
          {isNew(addedAt) && <span className="tag new">New</span>}
          {rest.bidStatus && <span className={`tag bid-${rest.bidStatus}`}>{STATUS_NAMES[rest.bidStatus]}</span>}
          {rest.moved && <span className="tag moved">Deadline moved</span>}
          {category && <span lang="it">{category}</span>}
        </p>
        {rest.children}
      </div>
      <div className="row-side">
        <strong className={value ? undefined : "faint"}>{formatMoney(value, currency)}</strong>
        <span className={documents ? "has-documents" : undefined}>{documentCount(documents)}</span>
        <NoticeId id={id} />
      </div>
    </article>
  );
}
