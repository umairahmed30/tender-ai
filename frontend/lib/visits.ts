// The last page outside a tender, so that the way back leads to the same list with its filters.
let list = "/";

const NAMES: [string, string][] = [
  ["/bids", "My bids"],
  ["/updates", "What's new"],
  ["/company", "My company"],
  ["/labels", "Labels"],
];

export function rememberPage(path: string, search: string): void {
  if (!path.startsWith("/tenders/")) list = search ? `${path}?${search}` : path;
}

export function lastList(): { href: string; name: string } {
  return { href: list, name: NAMES.find(([start]) => list.startsWith(start))?.[1] ?? "All tenders" };
}
