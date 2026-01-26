"use client";

import { useSyncExternalStore } from "react";

// The app has no login. The name is kept in this browser and written into the history.
const KEY = "tender-ai-person";
const listeners = new Set<() => void>();
let name: string | null = null;

/** The name of the person at this computer, or "" when nobody gave one. */
export function personName(): string {
  if (name === null) {
    try {
      name = localStorage.getItem(KEY) ?? "";
    } catch {
      name = "";
    }
  }
  return name;
}

/** Keep a new name and show it everywhere at once. */
export function setPersonName(next: string): void {
  name = next.replace(/\s+/g, " ").trim().slice(0, 60);
  try {
    localStorage.setItem(KEY, name);
  } catch {
    // Without storage the name lasts until the page is loaded again.
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** The same name for a component, which follows every change. */
export const usePerson = () => useSyncExternalStore(subscribe, personName, () => "");

/** "Sara Rossi" as "SR". */
export const initials = (text: string) =>
  text
    .split(" ")
    .filter(Boolean)
    .map((part) => part[0]!.toUpperCase())
    .join("")
    .slice(0, 2);
