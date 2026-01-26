// The last page outside a tender, so that the way back leads to the same list with its filters.
let list = "/tenders";

const NAMES: [string, string][] = [
  ["/tenders", "All tenders"],
  ["/bids", "My bids"],
  ["/updates", "What's new"],
  ["/company", "My company"],
  ["/labels", "Labels"],
  ["/documents", "Files to add"],
];

/** Remember a page as the one to go back to. Pages inside a tender do not count. */
export function rememberPage(path: string, search: string): void {
  if (!path.startsWith("/tenders/")) list = search ? `${path}?${search}` : path;
}

/** Where "back" leads from a tender, and what to call it. */
export function lastList(): { href: string; name: string } {
  return { href: list, name: NAMES.find(([start]) => list.startsWith(start))?.[1] ?? "Today" };
}
