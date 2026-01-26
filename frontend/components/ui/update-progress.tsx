import { useT } from "#i18n";
import { formatCount } from "@/lib/format";
import type { Updates } from "@/lib/types";

/** How far a running update is, counted over all its steps. */
export function UpdateProgress({ progress }: { progress: Updates["progress"] }) {
  const t = useT();
  const part = progress?.total ? (progress.done ?? 0) / progress.total : 0;
  const share = progress ? ((progress.number - 1 + part) / progress.steps) * 100 : 0;
  return (
    <div className="update-progress">
      <p>
        <strong>
          {progress
            ? t("Step {0} of {1}: {2}", progress.number, progress.steps, t(progress.name))
            : t("Starting the update")}
        </strong>
        {progress?.total ? t(", {0} of {1}", formatCount(t, progress.done ?? 0), formatCount(t, progress.total)) : ""}
      </p>
      <div
        role="progressbar"
        aria-label={t("Progress of the update")}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(share)}
      >
        <span style={{ transform: `scaleX(${share / 100})` }} />
      </div>
    </div>
  );
}
