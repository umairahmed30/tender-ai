import { expect, it } from "vitest";

import { bidChanges, bidColumns, groupBids } from "@/lib/bids";
import type { Bid, BidItem, BidStatus } from "@/lib/types";

const bid = (change: Partial<Bid> = {}): Bid => ({
  status: "interested",
  notes: "",
  started_at: "",
  updated_at: "",
  moved_from: null,
  new_documents: false,
  ...change,
});
const item = (tender_id: string, status: BidStatus) => ({ tender_id, bid: bid({ status }) }) as BidItem;

it("groups bids by what is left to do and keeps their order", () => {
  const groups = groupBids([item("a", "lost"), item("b", "preparing"), item("c", "interested"), item("d", "won")]);
  expect(groups.map((group) => [group.title, group.bids.map((found) => found.tender_id)])).toEqual([
    ["To prepare", ["b", "c"]],
    ["Finished", ["a", "d"]],
  ]);
  expect(groupBids([])).toEqual([]);
});

it("keeps every step of the board, also when it is empty", () => {
  const columns = bidColumns([item("a", "lost"), item("b", "preparing"), item("c", "won")]);
  expect(columns.map((column) => [column.title, column.bids.map((found) => found.tender_id)])).toEqual([
    ["Interested", []],
    ["Preparing", ["b"]],
    ["Submitted", []],
    ["Finished", ["a", "c"]],
  ]);
});

it("lists the changes to confirm", () => {
  expect(bidChanges(bid(), "2027-01-20 12:00")).toEqual([]);
  expect(bidChanges(bid({ moved_from: "2027-01-08 12:00", new_documents: true }), "2027-01-20 12:00")).toEqual([
    "Deadline moved from 8 Jan 2027, 12:00 to 20 Jan 2027, 12:00",
    "New or changed buyer documents",
  ]);
});
