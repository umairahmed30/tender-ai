import { daysLeft } from "@/lib/format";

const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/** The deadline, first in every row: it decides whether a tender is worth opening. */
export function Due({ value, full = false }: { value: string | null; full?: boolean }) {
  const days = daysLeft(value);
  if (days === null) {
    return (
      <div className="due" data-state="unknown">
        <strong>No date</strong>
        <span>Not recorded</span>
      </div>
    );
  }
  const state = days < 0 ? "closed" : days <= 7 ? "soon" : "open";
  const left = days < 0 ? "Closed" : days === 0 ? "Closes today" : days === 1 ? "1 day left" : `${days} days left`;
  const time = /[ T](\d\d:\d\d)/.exec(value!)?.[1];
  // "15 Jan" is clear in a list, unless it is a year away or already past.
  const showYear = full || days < 0 || days > 330;
  return (
    <div className="due" data-state={state}>
      <span className="sr-only">Deadline </span>
      <strong>
        {day.format(new Date(value!.slice(0, 10)))}
        {showYear && ` ${value!.slice(0, 4)}`}
      </strong>
      <span className="due-left">{left}</span>
      {time && <span>{full ? `at ${time}, Italian time` : `at ${time}`}</span>}
    </div>
  );
}
