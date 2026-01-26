import { Fragment, type ReactNode, createElement } from "react";

import { IT } from "./it";
import { fromServer } from "./it-server";

export type Lang = "en" | "it";
export const LANGS: Record<Lang, string> = { en: "English", it: "Italiano" };
/** The server reads this cookie, so a page arrives in the right language. */
export const LANG_COOKIE = "tender-lang";

/**
 * Translate a text of the app. The English text is the key, with {0}, {1} for what changes.
 * Texts of the Python server go through it too. Anything unknown, such as a task that a person
 * wrote, comes back as it is.
 */
export interface T {
  (text: string, ...values: (string | number)[]): string;
  lang: Lang;
  /** For dates and numbers. */
  locale: string;
}

const fill = (text: string, values: (string | number)[]) =>
  values.length ? text.replace(/\{(\d)\}/g, (whole, index: string) => String(values[Number(index)] ?? whole)) : text;

const italian = (text: string): string => (Object.hasOwn(IT, text) ? IT[text]! : (fromServer(text, italian) ?? text));

function make(lang: Lang, locale: string, look: (text: string) => string): T {
  return Object.assign((text: string, ...values: (string | number)[]) => fill(look(text), values), { lang, locale });
}

/** One translator for each language. English texts come back as they are. */
export const TRANSLATORS: Record<Lang, T> = {
  en: make("en", "en-GB", (text) => text),
  it: make("it", "it-IT", italian),
};

export const isLang = (value: string | undefined): value is Lang => value === "en" || value === "it";

const YEAR = 365 * 24 * 60 * 60;

/** Keep the choice in this browser. */
export function rememberLang(lang: Lang): void {
  document.cookie = `${LANG_COOKIE}=${lang}; path=/; max-age=${YEAR}; samesite=lax`;
}

/** Read the first language of a browser that the app has. */
export function browserLang(header: string | null): Lang {
  for (const part of (header ?? "").split(",")) {
    const code = part.trim().slice(0, 2).toLowerCase();
    if (isLang(code)) return code;
  }
  return "en";
}

/** A sentence with links or bold words inside. Each language can put them where it needs them. */
export function rich(t: T, text: string, ...nodes: ReactNode[]): ReactNode {
  const parts = t(text).split(/\{(\d)\}/);
  return createElement(Fragment, null, ...parts.map((part, index) => (index % 2 ? nodes[Number(part)] : part)));
}
