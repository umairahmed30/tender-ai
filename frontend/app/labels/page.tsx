import Link from "next/link";

import { rich } from "#i18n";
import { LoadProblem } from "@/components/ui/load-problem";
import { attempt, getLabelSets } from "@/lib/api";
import { getT, pageTitle } from "@/lib/i18n/server";
import { FIELDS, labelAddress, SET_NAMES } from "@/lib/labels";

export const generateMetadata = pageTitle("Check the labels");

/** The answer keys. They measure how good the reading is, so a person has to check them. Not in the menu. */
export default async function LabelsPage() {
  const t = await getT();
  const result = await attempt(getLabelSets());
  if ("error" in result)
    return <LoadProblem title={t("The labels are not available")} message={result.error.message} />;
  const unclear = result.data.flatMap((set) => set.unclear);
  return (
    <div className="page labels">
      <h1>{t("Check the labels")}</h1>
      <p className="muted">
        {t(
          "The accuracy numbers compare the app with these answers. An AI model wrote them as drafts, so a person has to check them. Start with the first group: it counts the most.",
        )}
      </p>
      <ul className="label-sets">
        {result.data.map((set) => {
          const done = set.correct + set.corrected + set.unsure;
          return (
            <li key={set.name} className="panel">
              <div>
                <h2>{t(SET_NAMES[set.name] ?? set.name)}</h2>
                <p className="hint">
                  {t("{0} tenders, file", set.tenders)} <code>{`${set.name}.json`}</code>
                </p>
              </div>
              <div className="label-progress">
                <progress max={set.total} value={done} aria-label={t("{0} of {1} checked", done, set.total)} />
                <p>
                  {rich(
                    t,
                    "{0} of {1} checked{2}",
                    <strong>{done}</strong>,
                    set.total,
                    done > 0 && t(": {0} correct, {1} corrected, {2} not sure", set.correct, set.corrected, set.unsure),
                  )}
                </p>
              </div>
              {set.next ? (
                <Link className={done ? "button" : "button primary"} href={labelAddress(set.next)}>
                  {done ? t("Continue") : t("Start")}
                </Link>
              ) : (
                <span className="tag new">{t("Finished")}</span>
              )}
            </li>
          );
        })}
      </ul>
      {unclear.length > 0 && (
        <section className="panel label-unclear">
          <h2>{t("For an Italian speaker")}</h2>
          <p className="hint">
            {t(
              "The meaning or the translation of these {0} quotes is not certain. Someone who speaks Italian should answer them.",
              unclear.length,
            )}
          </p>
          <ul>
            {unclear.map((link) => (
              <li key={labelAddress(link)}>
                <Link href={labelAddress(link)}>
                  {t("{0}, tender {1}", t(FIELDS[link.field]!.name), link.tender_id)}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
