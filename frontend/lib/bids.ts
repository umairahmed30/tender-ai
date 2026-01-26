import { daysLeft, formatDate } from "./format";
import type { T } from "./i18n/translate";
import type { Bid, BidItem, BidStatus } from "./types";

/** The steps of a bid, in their order. */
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
export function bidChanges(t: T, bid: Bid, deadline: string | null): string[] {
  return [
    bid.moved_from && t("Deadline moved from {0} to {1}", formatDate(t, bid.moved_from), formatDate(t, deadline)),
    bid.new_documents && t("New or changed buyer documents"),
  ].filter((text): text is string => Boolean(text));
}

/** Still to be sent, with a week or less to go. */
export function isUrgent(item: BidItem, now?: string): boolean {
  const days = daysLeft(item.deadline_at || item.deadline, now);
  return ["interested", "preparing"].includes(item.bid.status) && days !== null && days >= 0 && days <= 7;
}

/** How many bids still have to be sent within a week. */
export const closingBids = (bids: BidItem[], now?: string) => bids.filter((item) => isUrgent(item, now)).length;
