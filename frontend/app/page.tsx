import {
  BadgeCheck,
  Building2,
  CalendarClock,
  CircleCheck,
  ChevronRight,
  FileUp,
  Gavel,
  ListTodo,
  type LucideIcon,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import Link from "next/link";

import { rich, useT } from "#i18n";
import { TenderRow } from "@/components/tenders/tender-row";
import { GetStarted } from "@/components/today/get-started";
import { Reminders } from "@/components/bids/reminders";
import { ClosingChart } from "@/components/today/closing-chart";
import { Refresh } from "@/components/today/refresh";
import { Ledger } from "@/components/ui/ledger";
import { LoadProblem } from "@/components/ui/load-problem";
import { Problem } from "@/components/ui/problem";
import { UpdateProgress } from "@/components/ui/update-progress";
import {
  attempt,
  getBids,
  getCompanies,
  getMissing,
  getReminders,
  getTenders,
  getHealth,
  getToday,
  getUnread,
  getUpdates,
} from "@/lib/api";
import { countOf, daysAgo, formatCount, formatDate, longDay, romeNow } from "@/lib/format";
import { type Freshness, freshness } from "@/lib/freshness";
import { closingBids } from "@/lib/bids";
import { endingCertificates } from "@/lib/company";
import { getT } from "@/lib/i18n/server";
import { regionNames } from "@/lib/titles";

/** The home page: what is urgent today, and which tenders close soon. */
export default async function TodayPage() {
  const t = await getT();
  const [health, today, companies, unread, bids, updates, missing, reminders] = await Promise.all([
    attempt(getHealth()),
    attempt(getToday()),
    attempt(getCompanies()),
    attempt(getUnread()),
    attempt(getBids()),
    attempt(getUpdates(7)),
    attempt(getMissing(new URLSearchParams({ group: "person", limit: "1" }))),
    attempt(getReminders()),
  ]);
  if ("error" in today) return <LoadProblem title={t("Today is not available")} message={today.error.message} />;
  const { open, added, week, tasks: due, days } = today.data;
  const company = "data" in companies ? companies.data[0] : undefined;
  const update = "data" in updates ? updates.data : null;

  const fresh = update && freshness(t, update);
  const first = "data" in health && health.data.tenders === 0;

  const tasks: { icon: LucideIcon; tone: string; count: number; one: string; text: string; href: string }[] = [
    {
      icon: Gavel,
      tone: "red",
      count: "data" in bids ? closingBids(bids.data) : 0,
      one: t("of your bids closes within 7 days"),
      text: t("of your bids close within 7 days"),
      href: "/bids",
    },
    {
      icon: ListTodo,
      tone: "red",
      count: due,
      one: t("task of your bids is late or due within 7 days"),
      text: t("tasks of your bids are late or due within 7 days"),
      href: "/bids",
    },
    {
      icon: CalendarClock,
      tone: "amber",
      count: "data" in unread ? unread.data.bids : 0,
      one: t("of your bids has a change to confirm"),
      text: t("of your bids have a change to confirm"),
      href: "/bids",
    },
    {
      icon: Building2,
      tone: "green",
      count: "data" in unread ? unread.data.companies : 0,
      one: t("unread change for your company"),
      text: t("unread changes for your company"),
      href: "/updates",
    },
    {
      icon: BadgeCheck,
      tone: "amber",
      count: company ? endingCertificates(company.profile, romeNow().slice(0, 10)).length : 0,
      one: t("certificate of your company ends within 60 days or has ended"),
      text: t("certificates of your company end within 60 days or have ended"),
      href: "/company",
    },
    {
      icon: Sparkles,
      tone: "green",
      count: added,
      one: t("tender added since yesterday"),
      text: t("tenders added since yesterday"),
      href: "/tenders?days=2",
    },
    {
      icon: CalendarClock,
      tone: "amber",
      count: update?.moved.length ?? 0,
      one: t("deadline moved in the last 7 days"),
      text: t("deadlines moved in the last 7 days"),
      href: "/updates",
    },
    {
      icon: FileUp,
      tone: "blue",
      count: "data" in missing ? missing.data.total : 0,
      one: t("tender waits for files that you can add"),
      text: t("tenders wait for files that you can add"),
      href: "/documents",
    },
  ];
  const waiting = tasks.filter(({ count }) => count > 0);

  if (first) {
    return (
      <div className="page today">
        <header className="today-head">
          <div>
            <h1>{longDay(t, romeNow())}</h1>
            <p>{t("Italian public tenders, with the page behind every rule.")}</p>
          </div>
        </header>
        <Refresh running={Boolean(update?.running)} />
        <GetStarted company={company?.name ?? null} updates={update} />
      </div>
    );
  }

  return (
    <div className="page today">
      <header className="today-head">
        <div>
          <h1>{longDay(t, romeNow())}</h1>
          <p>
            {rich(
              t,
              "{0} open. {1} of them close in the next 7 days.",
              <Link href="/tenders">{countOf(t, open, "tender")}</Link>,
              <Link href="/tenders?closes=week">{formatCount(t, week)}</Link>,
            )}
          </p>
        </div>
        {update && (
          <Link href="/updates" className="today-update">
            {update.running ? (
              <UpdateProgress progress={update.progress} />
            ) : (
              <p>
                {update.last_run
                  ? t("Last update {0}", formatDate(t, update.last_run.finished_at))
                  : t("No update has finished yet")}
              </p>
            )}
          </Link>
        )}
      </header>
      <Refresh running={Boolean(update?.running)} />
      {fresh && (fresh.state === "old" || fresh.state === "never") && <StaleNote fresh={fresh} />}
      <Reminders reminders={"data" in reminders ? reminders.data : []} />
      <ClosingChart days={days} />
      <div className="today-columns">
        <Choice company={company} />
        <section>
          <h2>{t("Needs a look")}</h2>
          {waiting.length ? (
            <ul className="panel tasks">
              {waiting.map(({ icon: Icon, tone, count, one, text, href }) => (
                <li key={text}>
                  <Link href={href}>
                    <span className="task-icon" data-tone={tone}>
                      <Icon aria-hidden="true" />
                    </span>
                    <span>
                      <strong>{formatCount(t, count)}</strong> {count === 1 ? one : text}
                    </span>
                    <ChevronRight aria-hidden="true" />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="panel all-done">
              <CircleCheck aria-hidden="true" />
              {t("Nothing waits for you.")}
            </p>
          )}
        </section>
      </div>
    </div>
  );
}

/** Tenders and deadlines change every day, so old data can mislead. */
function StaleNote({ fresh }: { fresh: Freshness }) {
  const t = useT();
  return (
    <p className="panel stale">
      <TriangleAlert aria-hidden="true" />
      <span>
        <strong>{t("These tenders may be out of date.")}</strong>{" "}
        {t(
          "{0} Deadlines can have moved since.",
          fresh.state === "never" ? t("No update has finished yet.") : t("{0}, more than 2 days ago.", fresh.text),
        )}
      </span>
      <Link href="/updates" className="button">
        {t("Go to the update")}
      </Link>
    </p>
  );
}

/** The best open tenders for the first saved company, or the largest new ones without a company. */
async function Choice({ company }: { company?: { id: number; name: string } }) {
  const t = await getT();
  const query = new URLSearchParams({ open_only: "true", hidden: "without", limit: "5" });
  if (company) {
    query.set("company", String(company.id));
    query.set("fitting", "true");
    query.set("sort", "fit");
  } else {
    query.set("sort", "value");
    query.set("added_since", daysAgo(7));
  }
  const result = await attempt(getTenders(query));
  const { items, total } = "data" in result ? result.data : { items: [], total: 0 };
  return (
    <section>
      <div className="page-head">
        <h2>{company ? t("Best for {0}", company.name) : t("Largest new tenders this week")}</h2>
        {total > items.length && (
          <Link href={company ? `/tenders?company=${company.id}&fits=1&sort=fit` : "/tenders?days=7&sort=value"}>
            {t("See all {0}", formatCount(t, total))}
          </Link>
        )}
      </div>
      {!company && (
        <p className="panel invite">
          <Building2 aria-hidden="true" />
          <span>{t("Tell us what your company does, and this list shows the tenders that fit it best.")}</span>
          <Link href="/company" className="button primary">
            {t("Add my company")}
          </Link>
        </p>
      )}
      {"error" in result ? (
        <LoadProblem title={t("Tenders are not available")} message={result.error.message} />
      ) : items.length ? (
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
              region={regionNames(t, tender.place_of_performance)}
              fit={tender.fit}
              kind={tender.kind}
            />
          ))}
        </Ledger>
      ) : (
        <Problem title={company ? t("No open tender fits yet") : t("No new tenders this week")}>
          {company ? (
            <Link href="/company">{t("Add more kinds of work or regions")}</Link>
          ) : (
            <Link href="/updates">{t("Start an update")}</Link>
          )}
        </Problem>
      )}
    </section>
  );
}
