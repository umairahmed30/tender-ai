import { describe, expect, it } from "vitest";

import { firstSteps, freshness } from "@/lib/freshness";
import type { Updates } from "@/lib/types";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

const run = (finished_at: string) => ({ finished_at }) as Updates["last_run"];
const now = "2026-12-30 14:00";

describe("freshness", () => {
  it("warns only when the last complete update is more than two days old", () => {
    expect(freshness(en, { running: false, last_run: run("2026-12-28 14:00") }, now)).toEqual({
      state: "fresh",
      text: "Updated 28 Dec",
    });
    expect(freshness(en, { running: false, last_run: run("2026-12-28 13:59") }, now).state).toBe("old");
  });

  it("gives the year only when it is another one", () => {
    expect(freshness(en, { running: false, last_run: run("2026-12-31 10:00") }, "2027-01-01 09:00").text).toBe(
      "Updated 31 Dec 2026",
    );
  });

  it("does not warn while an update runs", () => {
    expect(freshness(en, { running: true, last_run: run("2026-12-01 10:00") }, now).state).toBe("running");
    expect(freshness(en, { running: true, last_run: null }, now).state).toBe("running");
  });

  it("says when no update has finished", () => {
    expect(freshness(en, { running: false, last_run: null }, now)).toEqual({ state: "never", text: "No update yet" });
  });
});

describe("firstSteps", () => {
  it("shows what is done and what is running", () => {
    expect(firstSteps(en, null, false).map((step) => step.state)).toEqual(["open", "open", "later"]);
    expect(firstSteps(en, "Rossi", true).map((step) => step.state)).toEqual(["done", "running", "later"]);
    expect(firstSteps(en, "Rossi", false)[0]!.about).toContain("Rossi is saved");
  });

  it("warns that the first update takes long", () => {
    expect(firstSteps(en, null, false)[1]!.about).toContain("up to an hour");
  });
});
