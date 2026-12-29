import { expect, it } from "vitest";

import { lastList, rememberPage } from "@/lib/visits";

it("leads back to the last list with its filters", () => {
  expect(lastList()).toEqual({ href: "/", name: "All tenders" });
  rememberPage("/", "docs=1&page=3");
  rememberPage("/tenders/1-2026", "");
  rememberPage("/tenders/1-2026/requirements", "r=2");
  expect(lastList()).toEqual({ href: "/?docs=1&page=3", name: "All tenders" });
  rememberPage("/bids", "");
  expect(lastList()).toEqual({ href: "/bids", name: "My bids" });
});
