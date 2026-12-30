import "server-only";

import type { Metadata } from "next";
import { cookies, headers } from "next/headers";
import { cache, use } from "react";

import { browserLang, isLang, LANG_COOKIE, type T, TRANSLATORS } from "./translate";

/** The language a person chose, or else the one of the browser. */
export const getT = cache(async (): Promise<T> => {
  const chosen = (await cookies()).get(LANG_COOKIE)?.value;
  return TRANSLATORS[isLang(chosen) ? chosen : browserLang((await headers()).get("accept-language"))];
});

/** The same as in the browser, for parts of a page that are used on both sides. */
export const useT = (): T => use(getT());

/** The title of a page in the browser tab. */
export const pageTitle = (title: string) => async (): Promise<Metadata> => ({ title: (await getT())(title) });
export { rich } from "./translate";
