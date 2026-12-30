import Link from "next/link";

import { Problem } from "@/components/ui/problem";
import { RequirementsView } from "@/components/review/requirements-view";
import { TenderProblem } from "@/components/tenders/tender-problem";
import { getT, pageTitle } from "@/lib/i18n/server";
import { loadTender } from "@/lib/tender";

export const generateMetadata = pageTitle("Requirements");

/** Every finding beside its page. "?r=" opens one finding, and "?doc=&page=&quote=" one page of a file. */
export default async function RequirementsPage({ params, searchParams }: PageProps<"/tenders/[id]/requirements">) {
  const t = await getT();
  const result = await loadTender(params);
  if ("error" in result) return <TenderProblem message={result.error.message} />;
  const tender = result.data;
  const { r, doc, page, quote } = await searchParams;
  const place =
    typeof doc === "string" && Number(page) > 0
      ? { document: doc, page: Number(page), quote: typeof quote === "string" ? quote : "" }
      : undefined;
  if (!place && !tender.progress.total && !tender.outdated.length) {
    return (
      <Problem title={t("No rules found yet")}>
        {tender.document_count
          ? t("The saved files state no clear rule that we can recognize. There may still be one, so read them.")
          : t("Only the public notice is saved. Add the buyer's documents and we look for the rules in them.")}{" "}
        <Link href={`/tenders/${encodeURIComponent(tender.tender_id)}/files`}>{t("Go to the files")}</Link>
      </Problem>
    );
  }
  return <RequirementsView tender={tender} first={typeof r === "string" ? r : undefined} page={place} />;
}
