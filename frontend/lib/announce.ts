"use client";

import { useSyncExternalStore } from "react";

// One short message at a time. A new one takes the place of the last, so they never pile up.
const SHOWN_FOR = 5000;
const listeners = new Set<() => void>();
export interface Message {
  text: string;
  undo?: () => void;
}

const NONE: Message = { text: "" };
let message = NONE;
let timer: ReturnType<typeof setTimeout> | undefined;

function set(next: Message) {
  message = next;
  for (const listener of listeners) listener();
}

/** Say that something was saved. Problems are shown beside the control instead. */
export function announce(text: string, undo?: () => void): void {
  clearTimeout(timer);
  set({ text, undo });
  // Something to press needs more time.
  timer = setTimeout(() => set(NONE), undo ? 2 * SHOWN_FOR : SHOWN_FOR);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** The message to show now. Its text is empty when there is none. */
export const useMessage = () =>
  useSyncExternalStore(
    subscribe,
    () => message,
    () => NONE,
  );
