import type { MissingKind } from "./types";

/** Why a tender has no buyer documents, and what helps. */
export const MISSING: Record<MissingKind, { name: string; help: string }> = {
  not_visited: { name: "Not visited yet", help: "The next update looks for the documents." },
  not_yet: { name: "Not published yet", help: "The buyer has not added files. Every update looks again." },
  no_answer: {
    name: "The site did not answer",
    help: "Every update tries again. Many of these sites only answer visitors in Italy, so somebody there may have to download the documents.",
  },
  rules: { name: "The site does not allow tools", help: "Download the documents there and add them here." },
  blocked: { name: "The site checks for a person", help: "Download the documents there and add them here." },
  not_found: {
    name: "Tender not found on the site",
    help: "The link opens a general page. Search for the tender there and add its documents here.",
  },
  no_files: { name: "No files found", help: "The page shows none without a login, or in a way the tool cannot read." },
  no_link: { name: "No link", help: "The notice gives no web page. Ask the buyer for the documents." },
};
