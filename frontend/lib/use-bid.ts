"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { useT } from "#i18n";
import { announce } from "./announce";
import { STATUS_NAMES } from "./bids";
import { call, post } from "./post";
import type { BidStatus, Task } from "./types";

export type TaskChange = Partial<Pick<Task, "title" | "person" | "due" | "status" | "notes">> & { done?: boolean };

const JSON_TYPE = { "Content-Type": "application/json" };

/** Change one bid or its checklist, then show the page again with the saved state. */
export function useBid(tenderId: string) {
  const t = useT();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, start] = useTransition();
  const address = `/api/bids/${encodeURIComponent(tenderId)}`;

  /** `now` shows the change at once, before the server has answered. */
  function run(action: () => Promise<unknown>, done?: () => void, now?: () => void, message = "") {
    setError("");
    start(async () => {
      now?.();
      try {
        await action();
        done?.();
        if (message) announce(message);
        // Still part of the same change, so the page does not jump back in between.
        start(() => router.refresh());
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
            headers: JSON_TYPE,
            body: JSON.stringify(change),
          }),
        done,
        undefined,
        change.status ? t("Bid moved to {0}", t(STATUS_NAMES[change.status])) : t("Notes saved"),
      ),
    confirm: () => run(() => post(`${address}/seen`, {}), undefined, undefined, t("Changes confirmed")),
    addTasks: (tasks: Pick<Task, "title">[], done?: () => void) => run(() => post(`${address}/tasks`, { tasks }), done),
    changeTask: (id: number, change: TaskChange, now: () => void) =>
      run(
        () => call(`${address}/tasks/${id}`, { method: "PUT", headers: JSON_TYPE, body: JSON.stringify(change) }),
        undefined,
        now,
      ),
    removeTask: (id: number, now: () => void) =>
      run(() => call(`${address}/tasks/${id}`, { method: "DELETE" }), undefined, now),
    remove: () =>
      run(() => call(address, { method: "DELETE" }), undefined, undefined, t("You no longer follow this tender")),
  };
}
