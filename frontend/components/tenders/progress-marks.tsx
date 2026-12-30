import { CircleCheck, ListChecks, TriangleAlert } from "lucide-react";

import { attempt, getMarks } from "@/lib/api";
import { getT } from "@/lib/i18n/server";
import { describeConflicts } from "@/lib/overview";

/** Conflicts and checks of one row. The list does not wait for them, they come a moment later. */
export async function ProgressMarks({ id, ids }: { id: string; ids: string }) {
  const t = await getT();
  const result = await attempt(getMarks(ids));
  const progress = "data" in result ? result.data[id] : undefined;
  if (!progress?.total) return null;
  const { conflicts, checked, total } = progress;
  const Icon = checked === total ? CircleCheck : ListChecks;
  return (
    <>
      {conflicts > 0 && (
        <span className="tag conflict">
          <TriangleAlert aria-hidden="true" />
          {describeConflicts(t, conflicts)}
        </span>
      )}
      <span className="quiet">
        <Icon aria-hidden="true" />
        {checked ? t("{0} of {1} checked", checked, total) : t("Not checked yet")}
      </span>
    </>
  );
}
