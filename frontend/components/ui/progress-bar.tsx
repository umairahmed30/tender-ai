import type { Progress } from "@/lib/types";

export function ProgressBar({ progress }: { progress: Progress }) {
  const { checked, total } = progress;
  return (
    <div className="progress">
      <div
        role="progressbar"
        aria-label="Checked by a person"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={checked}
      >
        <span style={{ width: `${total ? (checked / total) * 100 : 0}%` }} />
      </div>
      <span>
        <strong>
          {checked} of {total}
        </strong>{" "}
        checked
      </span>
    </div>
  );
}
