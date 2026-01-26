import { Archive, Eye, Kanban, ListTodo, PencilRuler, Rows3, Send, type LucideIcon } from "lucide-react";
import Link from "next/link";

import { BidRow, BidTile } from "@/components/bids/bid-row";
import { OpenTasks, TaskAlerts } from "@/components/bids/open-tasks";
import { Reminders } from "@/components/bids/reminders";
import { Ledger } from "@/components/ui/ledger";
import { LoadProblem } from "@/components/ui/load-problem";
import { Problem } from "@/components/ui/problem";
import { Segmented } from "@/components/ui/segmented";
import { attempt, getBids, getReminders, getTasks } from "@/lib/api";
import { bidColumns, groupBids } from "@/lib/bids";
import { formatCount } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";
import type { BidStatus } from "@/lib/types";

export const generateMetadata = pageTitle("My bids");

const ICONS: Partial<Record<BidStatus, LucideIcon>> = {
  interested: Eye,
  preparing: PencilRuler,
  submitted: Send,
  won: Archive,
};

/** The tenders you follow: as a board, as a list, or all their open tasks. */
export default async function BidsPage({ searchParams }: PageProps<"/bids">) {
  const t = await getT();
  const { view } = await searchParams;
  const list = view === "list";
  const showTasks = view === "tasks";
  const [result, reminders, loaded] = await Promise.all([
    attempt(getBids()),
    attempt(getReminders()),
    attempt(getTasks()),
  ]);
  const tasks = "data" in loaded ? loaded.data : [];
  if ("error" in result) return <LoadProblem title={t("Your bids are not available")} message={result.error.message} />;
  const bids = result.data;
  return (
    <div className="page bids">
      <div className="page-head">
        <h1>{t("My bids")}</h1>
        {bids.length > 0 && (
          <Segmented
            label={t("View")}
            options={[
              { href: "/bids", name: t("Board"), on: !list && !showTasks, icon: Kanban },
              { href: "/bids?view=list", name: t("List"), on: list, icon: Rows3 },
              { href: "/bids?view=tasks", name: t("Tasks"), on: showTasks, icon: ListTodo },
            ]}
          />
        )}
      </div>
      <Reminders reminders={"data" in reminders ? reminders.data : []} />
      {!showTasks && <TaskAlerts tasks={tasks} />}
      {showTasks && bids.length > 0 && <OpenTasks tasks={tasks} />}
      {!bids.length && (
        <Problem title={t("No bids yet")}>
          {t(
            "Open a tender and press “Follow this tender”. It then appears here with your notes, closest deadline first.",
          )}{" "}
          <Link href="/company">{t("Find tenders for your company")}</Link>
        </Problem>
      )}
      {bids.length > 0 && !list && !showTasks && (
        <div className="board">
          {bidColumns(bids).map(({ title, status, bids: found }) => {
            const Icon = ICONS[status]!;
            return (
              <section key={title} data-empty={!found.length}>
                <h2>
                  <span className={`tag bid-${status}`}>
                    <Icon aria-hidden="true" />
                    {t(title)}
                  </span>
                  <span className="muted">{formatCount(t, found.length)}</span>
                </h2>
                {found.map((item) => (
                  <BidTile key={item.tender_id} item={item} />
                ))}
                {!found.length && <p className="board-none">{t("None")}</p>}
              </section>
            );
          })}
        </div>
      )}
      {list &&
        groupBids(bids).map(({ title, bids: found }) => (
          <section key={title}>
            <h2>
              {t(title)} <span className="muted">{formatCount(t, found.length)}</span>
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
