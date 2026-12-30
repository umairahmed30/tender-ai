"use client";

import { useSyncExternalStore } from "react";

import { type CompanyForm, EMPTY_FORM, savedForm } from "./company";
import type { Decision, MatchResponse } from "./types";

// The form is remembered in the browser. Results stay while moving between pages,
// so opening a tender and going back does not need a new search.

export interface CompanyState {
  form: CompanyForm;
  /** The number of the saved company in the form, or null for one that is not saved. */
  savedId: number | null;
  found: { data: MatchResponse; decision: Decision; count: number } | null;
}

const KEY = "tenderAi.company";
const ID_KEY = "tenderAi.companyId";
const START: CompanyState = { form: EMPTY_FORM, savedId: null, found: null };
const listeners = new Set<() => void>();
let state: CompanyState | null = null;

function current(): CompanyState {
  if (!state) {
    let text: string | null = null;
    let savedId: number | null = null;
    try {
      text = localStorage.getItem(KEY);
      savedId = Number(localStorage.getItem(ID_KEY)) || null;
    } catch {
      // Storage can be turned off; the form still works on this page.
    }
    state = { ...START, form: savedForm(text), savedId };
  }
  return state;
}

/** Change the form or the results, and tell every component that shows them. */
export function updateCompany(change: Partial<CompanyState>): void {
  state = { ...current(), ...change };
  try {
    if (change.form) localStorage.setItem(KEY, JSON.stringify(change.form));
    if (change.savedId !== undefined) localStorage.setItem(ID_KEY, String(change.savedId ?? ""));
  } catch {
    // See above.
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The form and the results. On the server both are empty, because the browser keeps them. */
export const useCompany = () => useSyncExternalStore(subscribe, current, () => START);
