import { countOf, documentCount } from "./format";
import type { T } from "./i18n/translate";
import type { Progress, TenderDetail } from "./types";

/** What is saved of the buyer's documents, in a few words. */
export function describeFiles(
  t: T,
  tender: Pick<TenderDetail, "document_count" | "documents" | "reading" | "unread_documents">,
) {
  const count = tender.document_count;
  if (!count) return { good: false, main: t("Only the notice"), more: t("Add the buyer's documents") };
  const main = documentCount(t, count);
  if (tender.reading) return { good: false, main, more: t("Being read now") };
  if (tender.unread_documents) return { good: false, main, more: t("{0} not read yet", tender.unread_documents) };
  const pages = tender.documents.reduce((sum, file) => sum + file.pages, 0);
  return { good: true, main, more: t("{0} read", countOf(t, pages, "page")) };
}

/** How far the check by a person is. Checked findings do not mean that nothing is missing. */
export function describeChecks(t: T, { checked, total }: Pick<Progress, "checked" | "total">) {
  if (!total) return { good: false, main: t("Nothing to check yet"), more: t("No clear rule was found") };
  if (!checked)
    return { good: false, main: t("Not checked yet"), more: t("{0} to read", countOf(t, total, "finding")) };
  const left = total - checked;
  return {
    good: !left,
    main: t("{0} of {1} checked", checked, total),
    more: left ? t("{0} still to read", left) : t("Some rules may still be missing"),
  };
}

/** "2 conflicts": how often the documents and the notice disagree. */
export const describeConflicts = (t: T, count: number) => countOf(t, count, "conflict");
