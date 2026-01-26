import type { T } from "./i18n/translate";
import type { Match, Status } from "./types";

export interface Reason {
  status: Status;
  text: string;
}

/** "Cleaning — pulizia" as "Cleaning (pulizia)". */
function serviceName(t: T, text: string): string {
  const [name, words] = text.split(" — ");
  return words ? `${t(name!)} (${words})` : t(text);
}

/** Say each check in plain words, using the API's own text where it carries facts. */
export function reasons(t: T, match: Pick<Match, "signals" | "documents" | "rule_counts">): Reason[] {
  const checks = new Map(match.signals.map((signal) => [signal.name, signal]));
  const services = checks.get("services");
  const region = checks.get("region");
  const list: Reason[] = [];

  if (services?.status === "pass") {
    list.push({
      status: "pass",
      text: t("Your work: {0}", services.evidence.map((item) => serviceName(t, String(item))).join("; ")),
    });
    if (checks.get("cpv")?.status === "fail") {
      list.push({
        status: "review",
        text: t("Its official category is not one of yours, so read what the job really is."),
      });
    }
  } else {
    list.push({
      status: "review",
      text: t("Its official category is yours, but none of your words are in the title."),
    });
  }
  if (region && region.status !== "not_applicable") {
    const text = region.detail
      .replace(/^Region matched: (.*) \(notice place.*$/, (_whole, regions: string) =>
        t("In your regions: {0}", regions),
      )
      // The codes behind the names of the regions say nothing to a reader.
      .replace(
        /^Notice place \((.*)\) is outside profile regions \((.*)\)\.$/,
        (_whole, places: string, regions: string) =>
          t(
            "The work is in {0}, outside your regions ({1})",
            places.replace(/(?:, )?\b[A-Z]{2}[A-Z0-9]{1,3}\b/g, "").replace(/^, /, "") || places,
            regions,
          ),
      );
    list.push({ status: region.status, text: t(text) });
  }
  if (!match.documents) {
    list.push({
      status: "unknown",
      text: t("No buyer documents saved, so turnover and other rules were not checked."),
    });
    return list;
  }
  for (const name of ["turnover", "eligibility"]) {
    const check = checks.get(name);
    // "Check these rules" already says it once, so it is not repeated for every register.
    if (check)
      list.push({
        status: check.status,
        text: t(check.detail.replaceAll(" (Registration, check if it applies to you)", "")),
      });
  }
  const counts = match.rule_counts;
  if (counts && counts.pass + counts.fail > 0) {
    const text = t(
      "Rules against your company data: {0} met, {1} not met, {2} to check. Verify before bidding",
      counts.pass,
      counts.fail,
      counts.review + counts.unknown,
    );
    list.push({ status: counts.fail ? "fail" : "review", text });
  }
  return list;
}
