import { CalendarClock } from "lucide-react";

import { useT } from "#i18n";

/** Marks a tender whose deadline was moved. */
export function MovedTag() {
  const t = useT();
  return (
    <span className="tag moved">
      <CalendarClock aria-hidden="true" />
      {t("Deadline moved")}
    </span>
  );
}
