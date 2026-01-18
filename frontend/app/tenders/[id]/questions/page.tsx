import type { Metadata } from "next";
import Link from "next/link";

import { Problem } from "@/components/ui/problem";
import { QuestionsView } from "@/components/review/questions-view";
import { loadTender } from "@/lib/tender";

export const metadata: Metadata = { title: "Ask the documents" };

// File types that the Python side can read for questions.
const READABLE = new Set("pdf doc docx rtf odt xls xlsx ods xml txt csv p7m png jpg jpeg tif tiff bmp webp".split(" "));

export default async function QuestionsPage({ params }: PageProps<"/tenders/[id]/questions">) {
  const result = await loadTender(params);
  if ("error" in result) return null;
  const tender = result.data;
  if (!tender.documents.some((file) => READABLE.has(file.type.toLowerCase()))) {
    return (
      <Problem title="Nothing to ask yet">
        No readable documents are saved for this tender.{" "}
        <Link href={`/tenders/${encodeURIComponent(tender.tender_id)}/files`}>Add the buyer&apos;s documents</Link>
      </Problem>
    );
  }
  return <QuestionsView tender={tender} />;
}
