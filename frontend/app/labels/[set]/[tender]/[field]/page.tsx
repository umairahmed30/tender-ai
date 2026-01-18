import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { LabelCheck } from "@/components/review/label-check";
import { Problem } from "@/components/ui/problem";
import { attempt, getLabel } from "@/lib/api";
import { FIELDS } from "@/lib/labels";

export const metadata: Metadata = { title: "Check a label" };

export default async function LabelPage({ params }: PageProps<"/labels/[set]/[tender]/[field]">) {
  const { set, tender, field } = await params;
  if (!Object.hasOwn(FIELDS, field)) notFound();
  const result = await attempt(getLabel(set, tender, field));
  if ("error" in result) {
    if (result.error.status === 404) notFound();
    return <Problem title="This label is not available">{result.error.message}</Problem>;
  }
  return <LabelCheck key={`${set}-${tender}-${field}`} label={result.data} />;
}
