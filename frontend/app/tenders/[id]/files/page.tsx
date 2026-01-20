import type { Metadata } from "next";

import { FilesView } from "@/components/review/files-view";
import { loadTender } from "@/lib/tender";

export const metadata: Metadata = { title: "Files" };

export default async function FilesPage({ params }: PageProps<"/tenders/[id]/files">) {
  const result = await loadTender(params);
  return "error" in result ? null : <FilesView tender={result.data} />;
}
