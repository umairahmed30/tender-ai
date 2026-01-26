"use client";

import { Check } from "lucide-react";

import { useT } from "#i18n";
import { useMessage } from "@/lib/announce";

/** Confirms the last change, on screen and for screen readers. */
export function SavedMessage() {
  const t = useT();
  const { text, undo } = useMessage();
  return (
    <div className="saved-message" role="status">
      {text && (
        <p key={text}>
          <Check aria-hidden="true" />
          {text}
          {undo && (
            <button type="button" onClick={undo}>
              {t("Undo")}
            </button>
          )}
        </p>
      )}
    </div>
  );
}
