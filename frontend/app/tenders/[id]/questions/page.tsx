import Link from "next/link";

import { Problem } from "@/components/ui/problem";
import { QuestionsView } from "@/components/review/questions-view";
import { TenderProblem } from "@/components/tenders/tender-problem";
import { getT, pageTitle } from "@/lib/i18n/server";
import { loadTender } from "@/lib/tender";

export const generateMetadata = pageTitle("Ask the documents");

// File types that the Python side can read for questions.
const READABLE = new Set("pdf doc docx rtf odt xls xlsx ods xml txt csv p7m png jpg jpeg tif tiff bmp webp".split(" "));

/** Ask something about the documents. Answers are quotations with their page. */
export default async function QuestionsPage({ params }: PageProps<"/tenders/[id]/questions">) {
  const t = await getT();
  const result = await loadTender(params);
  if ("error" in result) return <TenderProblem message={result.error.message} />;
  const tender = result.data;
  if (!tender.documents.some((file) => READABLE.has(file.type.toLowerCase()))) {
    return (
      <Problem title={t("Nothing to ask yet")}>
        {t("No readable documents are saved for this tender.")}{" "}
        <Link href={`/tenders/${encodeURIComponent(tender.tender_id)}/files`}>{t("Add the buyer's documents")}</Link>
      </Problem>
    );
  }
  return <QuestionsView tender={tender} />;
}
