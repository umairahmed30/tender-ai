import type { Match, Status } from "./types";

export interface Reason {
  status: Status;
  text: string;
}

/** Say each check in plain words, using the API's own text where it carries facts. */
export function reasons(match: Match): Reason[] {
  const checks = new Map(match.signals.map((signal) => [signal.name, signal]));
  const services = checks.get("services");
  const region = checks.get("region");
  const list: Reason[] = [];

  if (services?.status === "pass") {
    list.push({
      status: "pass",
      text: `Your work: ${services.evidence.map((item) => String(item).replace(/ — (.+)$/, " ($1)")).join("; ")}`,
    });
    if (checks.get("cpv")?.status === "fail") {
      list.push({
        status: "review",
        text: "Its official category is not one of yours, so read what the job really is.",
      });
    }
  } else {
    list.push({ status: "review", text: "Its official category is yours, but none of your words are in the title." });
  }
  if (region && region.status !== "not_applicable") {
    const text = region.detail.replace(/^Region matched: (.*) \(notice place.*$/, "In your regions: $1");
    list.push({ status: region.status, text });
  }
  if (!match.documents) {
    list.push({ status: "unknown", text: "No buyer documents saved, so turnover and other rules were not checked." });
    return list;
  }
  for (const name of ["turnover", "eligibility"]) {
    const check = checks.get(name);
    // "Check these rules" already says it once, so it is not repeated for every register.
    if (check)
      list.push({
        status: check.status,
        text: check.detail.replaceAll(" (Registration, check if it applies to you)", ""),
      });
  }
  return list;
}
