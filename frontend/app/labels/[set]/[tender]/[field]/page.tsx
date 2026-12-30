import { notFound } from "next/navigation";

import { LabelCheck } from "@/components/review/label-check";
import { LoadProblem } from "@/components/ui/load-problem";
import { attempt, getLabel } from "@/lib/api";
import { LABEL_NOTES } from "@/lib/i18n/it-labels";
import { getT, pageTitle } from "@/lib/i18n/server";
import { FIELDS } from "@/lib/labels";

export const generateMetadata = pageTitle("Check a label");

/** One question of the answer key, beside the page that holds the answer. */
export default async function LabelPage({ params }: PageProps<"/labels/[set]/[tender]/[field]">) {
  const t = await getT();
  const { set, tender, field } = await params;
  if (!Object.hasOwn(FIELDS, field)) notFound();
  const result = await attempt(getLabel(set, tender, field));
  if ("error" in result) {
    if (result.error.status === 404) notFound();
    return <LoadProblem title={t("This label is not available")} message={result.error.message} />;
  }
  const { unclear, notes } = result.data;
  const note = (text: string | null) => (t.lang === "it" && text ? (LABEL_NOTES[text] ?? text) : text);
  return (
    <LabelCheck
      key={`${set}-${tender}-${field}`}
      label={{ ...result.data, unclear: note(unclear), notes: note(notes) }}
    />
  );
}
