import Link from "next/link";

import { rich, useT } from "#i18n";
import { KindTag } from "@/components/tenders/kind-tag";
import { LinkPending } from "@/components/ui/link-pending";
import { formatCount, longDay } from "@/lib/format";
import { KINDS } from "@/lib/ranges";
import type { ClosingDay, Kind } from "@/lib/types";

const KIND_LIST = Object.keys(KINDS) as Kind[];

/** One column for each day, split by kind of contract. A column opens the tenders of that day. */
export function ClosingChart({ days }: { days: ClosingDay[] }) {
  const t = useT();
  const weekday = new Intl.DateTimeFormat(t.locale, { weekday: "short", timeZone: "UTC" });
  // A phone shows only the first week, with its own scale.
  const highest = (count: number) => Math.max(1, ...days.slice(0, count).map(({ total }) => total));
  const scale = { "--all": highest(days.length), "--week": highest(7) } as React.CSSProperties;
  return (
    <section className="panel closing">
      <header>
        <h2>
          {rich(
            t,
            "Closing in the next {0}{1} days",
            <span className="wide">{days.length}</span>,
            <span className="narrow">7</span>,
          )}
        </h2>
        <p className="kinds">
          {KIND_LIST.map((kind) => (
            <KindTag key={kind} kind={kind} />
          ))}
        </p>
      </header>
      <ol className="columns" style={scale}>
        {days.map((item, index) => {
          const date = new Date(item.day);
          const name = index === 0 ? t("Today") : weekday.format(date);
          const kinds = KIND_LIST.filter((kind) => item[kind]);
          return (
            <li
              key={item.day}
              data-rest={[0, 6].includes(date.getUTCDay())}
              style={{ "--i": index } as React.CSSProperties}
            >
              <Link
                href={`/tenders?closes=${item.day}`}
                prefetch={false}
                aria-label={t(
                  "{0}: {1} close. {2}",
                  longDay(t, item.day),
                  item.total,
                  kinds.map((kind) => `${t(KINDS[kind])} ${item[kind]}`).join(", "),
                )}
              >
                <LinkPending />
                <span className="column">
                  <b>{item.total ? formatCount(t, item.total) : ""}</b>
                  <span className="bar" style={{ "--total": item.total } as React.CSSProperties}>
                    {kinds.map((kind) => (
                      <i key={kind} data-kind={kind} style={{ flexGrow: item[kind] }} />
                    ))}
                  </span>
                </span>
                <span className="day">
                  {name}
                  <b>{date.getUTCDate()}</b>
                </span>
                <span className="tip">
                  <strong>{longDay(t, item.day)}</strong>
                  {kinds.map((kind) => (
                    <span key={kind}>
                      <KindTag kind={kind} /> {item[kind]}
                    </span>
                  ))}
                  {!item.total && t("Nothing closes")}
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
