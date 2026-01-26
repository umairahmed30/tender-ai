import { useT } from "#i18n";
import { daysLeft, leftText } from "@/lib/format";

/** The deadline, as a calendar leaf in lists and in words on the tender page. */
export function Due({ value, full = false }: { value: string | null; full?: boolean }) {
  const t = useT();
  const monthDay = new Intl.DateTimeFormat(t.locale, { day: "numeric", month: "short", timeZone: "UTC" });
  const days = daysLeft(value);
  if (days === null) {
    return (
      <div className="due" data-state="unknown">
        <strong>{t("No date")}</strong>
        <span>{t("Not recorded")}</span>
      </div>
    );
  }
  const state = days < 0 ? "closed" : days <= 7 ? "soon" : "open";
  const left = leftText(t, days);
  const time = /[ T](\d\d:\d\d)/.exec(value!)?.[1];
  // "15 Jan" is clear, unless it is a year away or already past.
  const showYear = days < 0 || days > 330;
  const date = new Date(value!.slice(0, 10));
  if (!full) {
    const [day, month] = monthDay.format(date).split(" ");
    return (
      <div className="due" data-state={state}>
        <span className="sr-only">{t("Deadline")} </span>
        <span className="leaf">
          <span>{month}</span> <strong>{day}</strong>
        </span>
        <span className="due-text">
          <span className="due-left">{left}</span>
          {showYear && <span>{value!.slice(0, 4)}</span>}
          {time && <span>{t("at {0}", time)}</span>}
        </span>
      </div>
    );
  }
  return (
    <div className="due full" data-state={state}>
      <span className="sr-only">{t("Deadline")} </span>
      <strong>
        {monthDay.format(date)}
        {` ${value!.slice(0, 4)}`}
      </strong>
      <span className="due-left">{left}</span>
      {time && <span>{t("at {0}, Italian time", time)}</span>}
    </div>
  );
}
