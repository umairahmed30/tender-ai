import type { Metadata } from "next";
import Link from "next/link";

import { Problem } from "@/components/ui/problem";
import { attempt, getLabelSets } from "@/lib/api";
import { FIELDS, labelAddress, SET_NAMES } from "@/lib/labels";

export const metadata: Metadata = { title: "Check the labels" };

export default async function LabelsPage() {
  const result = await attempt(getLabelSets());
  if ("error" in result) return <Problem title="The labels are not available">{result.error.message}</Problem>;
  const unclear = result.data.flatMap((set) => set.unclear);
  return (
    <div className="page labels">
      <h1>Check the labels</h1>
      <p className="muted">
        The accuracy numbers compare the app with these answers. An AI model wrote them as drafts, so a person has to
        check them. Start with the first group: it counts the most.
      </p>
      <ul className="label-sets">
        {result.data.map((set) => {
          const done = set.correct + set.corrected + set.unsure;
          return (
            <li key={set.name} className="panel">
              <div>
                <h2>{SET_NAMES[set.name] ?? set.name}</h2>
                <p className="hint">
                  {set.tenders} tenders, file <code>{set.name}.json</code>
                </p>
              </div>
              <div className="label-progress">
                <progress max={set.total} value={done} aria-label={`${done} of ${set.total} checked`} />
                <p>
                  <strong>{done}</strong> of {set.total} checked
                  {done > 0 && `: ${set.correct} correct, ${set.corrected} corrected, ${set.unsure} not sure`}
                </p>
              </div>
              {set.next ? (
                <Link className={done ? "button" : "button primary"} href={labelAddress(set.next)}>
                  {done ? "Continue" : "Start"}
                </Link>
              ) : (
                <span className="tag new">Finished</span>
              )}
            </li>
          );
        })}
      </ul>
      {unclear.length > 0 && (
        <section className="panel label-unclear">
          <h2>For an Italian speaker</h2>
          <p className="hint">
            The meaning or the translation of these {unclear.length} quotes is not certain. Someone who speaks Italian
            should answer them.
          </p>
          <ul>
            {unclear.map((link) => (
              <li key={labelAddress(link)}>
                <Link href={labelAddress(link)}>
                  {FIELDS[link.field]!.name}, tender {link.tender_id}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
