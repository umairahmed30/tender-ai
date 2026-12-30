"use client";

import { useRef, useState } from "react";

import { useT } from "#i18n";
import { DocumentsCard } from "@/components/review/documents-card";
import { SourcePane } from "@/components/review/source-pane";
import type { Place, TenderDetail } from "@/lib/types";

/** The saved files, with a reader beside them. */
export function FilesView({ tender }: { tender: TenderDetail }) {
  const t = useT();
  const [place, setPlace] = useState<Place | null>(null);
  const pane = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const removed = place && !tender.documents.some((file) => file.name === place.document);

  function open(document: string) {
    setPlace({ document, page: 1, quote: "" });
    if (window.matchMedia("(max-width: 60rem)").matches)
      requestAnimationFrame(() => pane.current?.scrollIntoView({ block: "start" }));
  }

  return (
    <div className="split">
      <div ref={list} className="split-list">
        <DocumentsCard tender={tender} opened={place?.document} onOpen={open} />
      </div>
      <div ref={pane} className="split-source">
        <SourcePane
          tenderId={tender.tender_id}
          documents={tender.documents}
          place={removed ? null : place}
          onMove={setPlace}
          onBack={() => list.current?.scrollIntoView({ block: "start" })}
          empty={
            tender.document_count ? t("Choose a file to read it here.") : t("Files that you add can be read here.")
          }
        />
      </div>
    </div>
  );
}
