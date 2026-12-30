import { expect, it } from "vitest";

import { lastList, rememberPage } from "@/lib/visits";

it("leads back to the last list with its filters", () => {
  expect(lastList()).toEqual({ href: "/tenders", name: "All tenders" });
  rememberPage("/tenders", "docs=1&page=3");
  rememberPage("/tenders/1-2026", "");
  rememberPage("/tenders/1-2026/requirements", "r=2");
  expect(lastList()).toEqual({ href: "/tenders?docs=1&page=3", name: "All tenders" });
  rememberPage("/", "");
  expect(lastList()).toEqual({ href: "/", name: "Today" });
  rememberPage("/bids", "");
  expect(lastList()).toEqual({ href: "/bids", name: "My bids" });
});
