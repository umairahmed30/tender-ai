"use client";

import { useRef, useState } from "react";

import { useT } from "#i18n";
import { AskForm } from "@/components/review/ask-form";
import { SourcePane } from "@/components/review/source-pane";
import type { Place, TenderDetail } from "@/lib/types";

/** Ask the documents, and see each answer on its page. */
export function QuestionsView({ tender }: { tender: TenderDetail }) {
  const t = useT();
  const [place, setPlace] = useState<Place | null>(null);
  const pane = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);

  function open(next: Place, byHand: boolean) {
    setPlace(next);
    if (byHand && window.matchMedia("(max-width: 60rem)").matches)
      requestAnimationFrame(() => pane.current?.scrollIntoView({ block: "start" }));
  }

  return (
    <div className="split">
      <div ref={list} className="split-list">
        <header className="split-head">
          <h1>{t("Ask the documents")}</h1>
          <p className="hint">
            {t("Answers quote the page they come from. The first question on a tender can take a while.")}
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
          onBack={() => list.current?.scrollIntoView({ block: "start" })}
          empty={t("The page behind an answer appears here.")}
        />
      </div>
    </div>
  );
}
