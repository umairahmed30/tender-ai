"use client";

import { useSyncExternalStore } from "react";

// The app has no login. The name is kept in this browser and written into the history.
const KEY = "tender-ai-person";
const listeners = new Set<() => void>();
let name: string | null = null;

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

export const usePerson = () => useSyncExternalStore(subscribe, personName, () => "");

export const initials = (text: string) =>
  text
    .split(" ")
    .filter(Boolean)
    .map((part) => part[0]!.toUpperCase())
    .join("")
    .slice(0, 2);
