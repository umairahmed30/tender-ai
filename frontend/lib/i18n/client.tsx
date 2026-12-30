"use client";

import { createContext, useContext } from "react";

import { type Lang, TRANSLATORS } from "./translate";

const LangContext = createContext<Lang>("en");

/** Gives the language of the page to the parts that run in the browser. */
export function LangProvider({ lang, children }: { lang: Lang; children: React.ReactNode }) {
  return <LangContext value={lang}>{children}</LangContext>;
}

/** The translator in client components. Server components get theirs from server.ts, under the same name `#i18n`. */
export const useT = () => TRANSLATORS[useContext(LangContext)];
export { rich } from "./translate";
