import type { Finding } from "./checks";
import type { Check } from "./types";

/** Which findings the list shows. */
export type Show = "all" | "open" | "done";

/** The chosen one stays in view after its check, so the answer can be seen. */
export function isShown(item: Finding, show: Show, chosen: string | undefined): boolean {
  if (show === "all") return true;
  return Boolean(item.key) && (item.key === chosen || Boolean(item.check) === (show === "done"));
}

/**
 * The next finding to read after `key` was checked: the first unchecked one below it, or else
 * from the top. Under "Checked" nobody is working through a list, so nothing follows.
 */
export function nextToCheck(items: Finding[], key: string, show: Show): Finding | null {
  if (show === "done") return null;
  const at = items.findIndex((item) => item.key === key);
  const order = [...items.slice(at + 1), ...items.slice(0, Math.max(at, 0))];
  return order.find((item) => item.key && item.key !== key && !item.check) ?? null;
}

/** The finding above or below the chosen one, among those that are shown. Stops at the ends. */
export function neighbor(items: Finding[], chosen: string | undefined, step: 1 | -1): Finding | null {
  const at = items.findIndex((item) => item.key === chosen);
  if (at < 0) return items[0] ?? null;
  return items[at + step] ?? null;
}

/** What to send so that a finding is as it was before the last change. */
export function undoRequest(before: Check | null): RequestInit {
  return before ? checkRequest(before.result, before.note) : { method: "DELETE" };
}

/** The request that saves a decision about a finding. */
export function checkRequest(result: Check["result"], note = ""): RequestInit {
  return {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ result, note }),
  };
}

export type Shortcut = "next" | "previous" | "verify" | "wrong" | "reopen";

const KEYS: Record<string, Shortcut> = {
  j: "next",
  k: "previous",
  v: "verify",
  x: "wrong",
  u: "reopen",
  r: "reopen",
};

interface KeyPress {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  repeat: boolean;
  defaultPrevented: boolean;
  target: EventTarget | null;
}

/** Read a key press as a shortcut. Typing and the browser's own shortcuts are left alone. */
export function shortcut(event: KeyPress): Shortcut | null {
  if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return null;
  const target = event.target as { tagName?: string; isContentEditable?: boolean } | null;
  if (target?.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target?.tagName ?? "")) return null;
  const found = Object.hasOwn(KEYS, event.key.toLowerCase()) ? KEYS[event.key.toLowerCase()]! : null;
  // Holding a key may move on through the list, but must not check one rule after another.
  return event.repeat && found !== "next" && found !== "previous" ? null : found;
}
