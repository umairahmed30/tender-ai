"use client";

import { usePolling } from "@/lib/use-polling";

/** Keeps the page current while an update runs. Shows nothing. */
export function Refresh({ running }: { running: boolean }) {
  usePolling(running, 10);
  return null;
}
