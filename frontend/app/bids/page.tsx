import { Archive, Eye, Kanban, PencilRuler, Rows3, Send, type LucideIcon } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { BidRow, BidTile } from "@/components/bids/bid-row";
import { Ledger } from "@/components/ui/ledger";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { attempt, getBids } from "@/lib/api";
import { bidColumns, groupBids } from "@/lib/bids";
import { formatCount } from "@/lib/format";
import type { BidStatus } from "@/lib/types";

export const metadata: Metadata = { title: "My bids" };

const ICONS: Partial<Record<BidStatus, LucideIcon>> = {
  interested: Eye,
  preparing: PencilRuler,
  submitted: Send,
  won: Archive,
};

export default async function BidsPage({ searchParams }: PageProps<"/bids">) {
  const list = (await searchParams).view === "list";
  const result = await attempt(getBids());
  if ("error" in result) return <Problem title="Your bids are not available">{result.error.message}</Problem>;
  const bids = result.data;
  return (
    <div className="page bids">
      <div className="page-head">
        <h1>My bids</h1>
        {bids.length > 0 && (
          <Segmented
            label="View"
            options={[
              { href: "/bids", name: "Board", on: !list, icon: Kanban },
              { href: "/bids?view=list", name: "List", on: list, icon: Rows3 },
            ]}
          />
        )}
      </div>
      {!bids.length && (
        <Problem title="No bids yet">
          Open a tender and press “Follow this tender”. It then appears here with your notes, closest deadline first.{" "}
          <Link href="/company">Find tenders for your company</Link>
        </Problem>
      )}
      {bids.length > 0 && !list && (
        <div className="board">
          {bidColumns(bids).map(({ title, status, bids: found }) => {
            const Icon = ICONS[status]!;
            return (
              <section key={title} data-empty={!found.length}>
                <h2>
                  <span className={`tag bid-${status}`}>
                    <Icon aria-hidden="true" />
                    {title}
                  </span>
                  <span className="muted">{formatCount(found.length)}</span>
                </h2>
                {found.map((item) => (
                  <BidTile key={item.tender_id} item={item} />
                ))}
                {!found.length && <p className="board-none">None</p>}
              </section>
            );
          })}
        </div>
      )}
      {list &&
        groupBids(bids).map(({ title, bids: found }) => (
          <section key={title}>
            <h2>
              {title} <span className="muted">{formatCount(found.length)}</span>
            </h2>
            <Ledger>
              {found.map((item) => (
                <BidRow key={item.tender_id} item={item} />
              ))}
            </Ledger>
          </section>
        ))}
    </div>
  );
}
