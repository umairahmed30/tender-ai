"use client";

import { Moon, Sun } from "lucide-react";
import { useState } from "react";

import { useT } from "#i18n";
import { chooseTheme, type Theme } from "@/lib/theme";

/** Light or dark colors, for this browser only. */
export function ThemeSwitch({ start }: { start: Theme }) {
  const t = useT();
  const [theme, setTheme] = useState(start);
  const dark = theme === "dark";

  function change() {
    const next = dark ? "light" : "dark";
    chooseTheme(next);
    setTheme(next);
  }

  return (
    <button
      type="button"
      className="theme-switch"
      aria-label={t("Dark mode")}
      title={t("Dark mode")}
      aria-pressed={dark}
      onClick={change}
    >
      {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
    </button>
  );
}
