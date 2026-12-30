import { FilesView } from "@/components/review/files-view";
import { TenderProblem } from "@/components/tenders/tender-problem";
import { pageTitle } from "@/lib/i18n/server";
import { loadTender } from "@/lib/tender";

export const generateMetadata = pageTitle("Files");

/** The documents of a tender, and where to add more. */
export default async function FilesPage({ params }: PageProps<"/tenders/[id]/files">) {
  const result = await loadTender(params);
  if ("error" in result) return <TenderProblem message={result.error.message} />;
  return <FilesView tender={result.data} />;
}
