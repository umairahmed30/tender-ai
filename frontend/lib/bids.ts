import { formatDate } from "./format";
import type { Bid, BidItem, BidStatus } from "./types";

export const STATUS_NAMES: Record<BidStatus, string> = {
  interested: "Interested",
  preparing: "Preparing",
  submitted: "Submitted",
  won: "Won",
  lost: "Lost",
};
export const STATUSES = Object.keys(STATUS_NAMES) as BidStatus[];

const GROUPS: { title: string; statuses: BidStatus[] }[] = [
  { title: "To prepare", statuses: ["interested", "preparing"] },
  { title: "Submitted", statuses: ["submitted"] },
  { title: "Finished", statuses: ["won", "lost"] },
];

/** Split the bids by what is left to do. The API already sorts them by deadline. */
export function groupBids(bids: BidItem[]) {
  return GROUPS.map(({ title, statuses }) => ({
    title,
    bids: bids.filter((item) => statuses.includes(item.bid.status)),
  })).filter((group) => group.bids.length);
}

const COLUMNS: { title: string; status: BidStatus; statuses: BidStatus[] }[] = [
  { title: "Interested", status: "interested", statuses: ["interested"] },
  { title: "Preparing", status: "preparing", statuses: ["preparing"] },
  { title: "Submitted", status: "submitted", statuses: ["submitted"] },
  { title: "Finished", status: "won", statuses: ["won", "lost"] },
];

/** The columns of the board. Empty ones stay, so the steps are always visible. */
export function bidColumns(bids: BidItem[]) {
  return COLUMNS.map(({ statuses, ...column }) => ({
    ...column,
    bids: bids.filter((item) => statuses.includes(item.bid.status)),
  }));
}

/** Say what changed since the person last confirmed it. */
export function bidChanges(bid: Bid, deadline: string | null): string[] {
  return [
    bid.moved_from && `Deadline moved from ${formatDate(bid.moved_from)} to ${formatDate(deadline)}`,
    bid.new_documents && "New or changed buyer documents",
  ].filter((text): text is string => Boolean(text));
}
