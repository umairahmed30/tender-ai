"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { useT } from "#i18n";
import { type Lang, LANGS, rememberLang } from "@/lib/i18n/translate";

/** The language of the app, for this browser only. The texts of the tenders stay Italian. */
export function LangSwitch() {
  const t = useT();
  const router = useRouter();
  const [busy, start] = useTransition();

  function choose(lang: Lang) {
    rememberLang(lang);
    start(() => router.refresh());
  }

  return (
    <div className="lang-switch" role="group" aria-label={t("Language")} data-busy={busy}>
      {(Object.keys(LANGS) as Lang[]).map((lang) => (
        <button
          key={lang}
          type="button"
          lang={lang}
          title={LANGS[lang]}
          aria-label={LANGS[lang]}
          aria-pressed={t.lang === lang}
          onClick={() => choose(lang)}
        >
          {lang.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
