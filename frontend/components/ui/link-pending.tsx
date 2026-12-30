"use client";

import { useLinkStatus } from "next/link";

/** Put inside a link: marks it while the next page is on its way, so a click is answered at once. */
export function LinkPending() {
  return useLinkStatus().pending ? <span className="link-pending" aria-hidden="true" /> : null;
}
