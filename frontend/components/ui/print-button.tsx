"use client";

import { Printer } from "lucide-react";

import { useT } from "#i18n";

/** Open the browser's print window, which can also save a PDF. */
export function PrintButton() {
  const t = useT();
  return (
    <button type="button" className="button primary" onClick={() => window.print()}>
      <Printer aria-hidden="true" />
      {t("Print or save as PDF")}
    </button>
  );
}
