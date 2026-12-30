import { useT } from "#i18n";

interface Props {
  progress: { checked: number; total: number };
  label?: string;
  word?: string;
}

/** How much is done, as a bar and in words. */
export function ProgressBar({ progress, label, word }: Props) {
  const t = useT();
  const { checked, total } = progress;
  return (
    <div className="progress">
      <div
        role="progressbar"
        aria-label={label ?? t("Checked by a person")}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={checked}
      >
        <span style={{ transform: `scaleX(${total ? checked / total : 0})` }} />
      </div>
      <span>
        <strong>{t("{0} of {1}", checked, total)}</strong> {word ?? t("checked")}
      </span>
    </div>
  );
}
