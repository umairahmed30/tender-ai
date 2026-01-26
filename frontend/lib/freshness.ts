import { formatDate, romeNow } from "./format";
import type { T } from "./i18n/translate";
import type { Updates } from "./types";

const OLD_AFTER_DAYS = 2;

export interface Freshness {
  state: "running" | "never" | "old" | "fresh";
  /** Short words for the top bar. */
  text: string;
}

/** Say how current the saved tenders are. Update times are in Italian time, like `now`. */
export function freshness(t: T, updates: Pick<Updates, "running" | "last_run">, now = romeNow()): Freshness {
  if (updates.running) return { state: "running", text: t("Updating now") };
  const last = updates.last_run?.finished_at;
  if (!last) return { state: "never", text: t("No update yet") };
  const minutes =
    (Date.parse(`${now.replace(" ", "T")}Z`) - Date.parse(`${last.slice(0, 16).replace(" ", "T")}Z`)) / 60_000;
  const old = minutes > OLD_AFTER_DAYS * 24 * 60;
  return { state: old ? "old" : "fresh", text: t("Updated {0}", shortDay(t, last, now)) };
}

/** "28 Dec", with the year only when it is another one. */
function shortDay(t: T, day: string, now: string): string {
  const text = formatDate(t, day.slice(0, 10));
  return day.slice(0, 4) === now.slice(0, 4) ? text.slice(0, -5) : text;
}

export interface Step {
  title: string;
  about: string;
  href: string;
  action: string;
  state: "done" | "running" | "open" | "later";
}

/** The three steps for a new installation. */
export function firstSteps(t: T, company: string | null, running: boolean): Step[] {
  return [
    {
      title: t("Add your company"),
      about: company
        ? t("{0} is saved. Each update shows what fits it.", company)
        : t("Say what work you do and where, so the app can show the tenders that fit."),
      href: "/company",
      action: company ? t("Change it") : t("Add my company"),
      state: company ? "done" : "open",
    },
    {
      title: t("Start the first update"),
      about: running
        ? t("It is running now. Tenders appear here as its steps finish, so you can leave it alone.")
        : t(
            "It collects the open Italian tenders. The first one can take up to an hour. You can leave it running and close this page.",
          ),
      href: "/updates",
      action: running ? t("See the progress") : t("Go to the update"),
      state: running ? "running" : "open",
    },
    {
      title: t("Add missing documents"),
      about: t(
        "Some buyers' websites refuse automatic downloads. Once tenders arrive, you can add those files by hand.",
      ),
      href: "/documents",
      action: t("See the list"),
      state: "later",
    },
  ];
}
