"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { call, post } from "./post";
import type { BidStatus } from "./types";

/** Change one bid, then show the page again with the saved state. */
export function useBid(tenderId: string) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, start] = useTransition();
  const address = `/api/bids/${encodeURIComponent(tenderId)}`;

  function run(action: () => Promise<unknown>, done?: () => void) {
    setError("");
    start(async () => {
      try {
        await action();
        done?.();
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  return {
    busy,
    error,
    save: (change: { status?: BidStatus; notes?: string }, done?: () => void) =>
      run(
        () =>
          call(address, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(change),
          }),
        done,
      ),
    confirm: () => run(() => post(`${address}/seen`, {})),
    remove: () => run(() => call(address, { method: "DELETE" })),
  };
}
