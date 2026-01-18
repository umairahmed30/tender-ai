import type { Metadata } from "next";
import Link from "next/link";

import { Problem } from "@/components/ui/problem";
import { RequirementsView } from "@/components/review/requirements-view";
import { loadTender } from "@/lib/tender";

export const metadata: Metadata = { title: "Requirements" };

export default async function RequirementsPage({ params, searchParams }: PageProps<"/tenders/[id]/requirements">) {
  const result = await loadTender(params);
  if ("error" in result) return null;
  const tender = result.data;
  if (!tender.progress.total && !tender.outdated.length) {
    return (
      <Problem title="No rules found yet">
        {tender.document_count
          ? "The saved files state no clear rule that we can recognize. There may still be one, so read them."
          : "Only the public notice is saved. Add the buyer's documents and we look for the rules in them."}{" "}
        <Link href={`/tenders/${encodeURIComponent(tender.tender_id)}/files`}>Go to the files</Link>
      </Problem>
    );
  }
  const { r } = await searchParams;
  return <RequirementsView tender={tender} first={typeof r === "string" ? r : undefined} />;
}
