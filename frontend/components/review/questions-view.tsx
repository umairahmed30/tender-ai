"use client";

import { useRef, useState } from "react";

import { AskForm } from "@/components/review/ask-form";
import { SourcePane } from "@/components/review/source-pane";
import type { Place, TenderDetail } from "@/lib/types";

/** Ask the documents, and see each answer on its page. */
export function QuestionsView({ tender }: { tender: TenderDetail }) {
  const [place, setPlace] = useState<Place | null>(null);
  const pane = useRef<HTMLDivElement>(null);

  function open(next: Place, byHand: boolean) {
    setPlace(next);
    if (byHand && window.matchMedia("(max-width: 60rem)").matches) pane.current?.scrollIntoView({ block: "start" });
  }

  return (
    <div className="split">
      <div className="split-list">
        <header className="split-head">
          <h1>Ask the documents</h1>
          <p className="hint">
            Answers quote the page they come from. The first question on a tender can take a while.
          </p>
        </header>
        <div className="split-body">
          <AskForm tenderId={tender.tender_id} documents={tender.documents} onOpen={open} />
        </div>
      </div>
      <div ref={pane} className="split-source">
        <SourcePane
          tenderId={tender.tender_id}
          documents={tender.documents}
          place={place}
          onMove={setPlace}
          empty="The page behind an answer appears here."
        />
      </div>
    </div>
  );
}
