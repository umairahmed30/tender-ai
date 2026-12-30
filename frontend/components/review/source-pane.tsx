"use client";

import { ArrowUp, ChevronLeft, ChevronRight, FileText, Minus, Plus } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { useT } from "#i18n";
import { call } from "@/lib/post";
import { findQuote } from "@/lib/quote";
import type { PageView, Place, TenderDocument } from "@/lib/types";

const ZOOMS = [75, 100, 125, 150, 200];

interface Props {
  tenderId: string;
  documents: TenderDocument[];
  place: Place | null;
  onMove: (place: Place) => void;
  /** On a phone the document is below the list. This leads back up. */
  onBack?: () => void;
  empty: string;
}

/** The document beside the facts: one page of it, with the quoted words marked. */
export function SourcePane({ tenderId, documents, place, onMove, onBack, empty }: Props) {
  const t = useT();
  const [zoom, setZoom] = useState(1);
  const file = documents.find((item) => item.name === place?.document);
  if (!place) {
    return (
      <section className="source source-empty" aria-label={t("Source document")}>
        <FileText aria-hidden="true" />
        <p>{empty}</p>
      </section>
    );
  }
  const last = Math.max(file?.pages ?? 0, place.page);
  const go = (page: number) => onMove({ ...place, page });
  return (
    <section className="source" aria-label={t("Source document")}>
      <header className="source-head">
        {onBack && (
          <button type="button" className="button source-back" onClick={onBack}>
            <ArrowUp aria-hidden="true" />
            {t("Back to the list")}
          </button>
        )}
        <FileText aria-hidden="true" />
        <strong title={file?.label}>{file?.label ?? place.document}</strong>
        <div className="stepper" role="group" aria-label={t("Page")}>
          <button
            type="button"
            aria-label={t("Previous page")}
            disabled={place.page <= 1}
            onClick={() => go(place.page - 1)}
          >
            <ChevronLeft aria-hidden="true" />
          </button>
          <span aria-live="polite">{t("Page {0} of {1}", place.page, last)}</span>
          <button
            type="button"
            aria-label={t("Next page")}
            disabled={place.page >= last}
            onClick={() => go(place.page + 1)}
          >
            <ChevronRight aria-hidden="true" />
          </button>
        </div>
        <div className="stepper zoom" role="group" aria-label={t("Size")}>
          <button type="button" aria-label={t("Smaller")} disabled={!zoom} onClick={() => setZoom(zoom - 1)}>
            <Minus aria-hidden="true" />
          </button>
          <span>{ZOOMS[zoom]}%</span>
          <button
            type="button"
            aria-label={t("Larger")}
            disabled={zoom === ZOOMS.length - 1}
            onClick={() => setZoom(zoom + 1)}
          >
            <Plus aria-hidden="true" />
          </button>
        </div>
      </header>
      <SourcePage
        key={`${place.document}/${place.page}/${place.quote}`}
        tenderId={tenderId}
        place={place}
        zoom={ZOOMS[zoom]!}
      />
    </section>
  );
}

function SourcePage({ tenderId, place, zoom }: { tenderId: string; place: Place; zoom: number }) {
  const t = useT();
  const [view, setView] = useState<PageView | null>(null);
  const [error, setError] = useState("");
  const [picture, setPicture] = useState<"loading" | "ready" | "failed">("loading");
  const desk = useRef<HTMLDivElement>(null);
  const address = `/api/pages/${[tenderId, place.document].map(encodeURIComponent).join("/")}/${place.page}`;

  useEffect(() => {
    let current = true;
    call<PageView>(`${address}/view?${new URLSearchParams({ quote: place.quote.slice(0, 3000) })}`, {
      method: "GET",
    })
      .then((found) => current && setView(found))
      .catch((problem: Error) => current && setError(problem.message));
    return () => {
      current = false;
    };
  }, [address, place.quote]);

  // The picture can finish loading before this code runs, and then no event follows.
  const check = useCallback((image: HTMLImageElement | null) => {
    if (image?.complete) setPicture(image.naturalWidth ? "ready" : "failed");
  }, []);

  const asText = view && (!view.image || picture === "failed");
  const shown = Boolean(view && (asText || picture === "ready"));
  useEffect(() => {
    const box = desk.current;
    const mark = shown && box?.querySelector<HTMLElement>("[data-mark]");
    if (!box || !mark) return;
    // Only the document moves. scrollIntoView would also move the page around it.
    box.scrollTop += mark.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 3;
  }, [shown]);

  if (error) return <p className="error">{error}</p>;
  const parts = asText ? findQuote(view.text, place.quote) : null;
  return (
    <div
      ref={desk}
      className="desk"
      tabIndex={0}
      role="group"
      aria-label={t("Page {0}", place.page)}
      aria-busy={!shown}
    >
      {asText ? (
        <pre className="sheet sheet-text" lang="it" style={{ fontSize: `${zoom}%` }}>
          {parts ? (
            <>
              {parts[0]}
              <mark data-mark>{parts[1]}</mark>
              {parts[2]}
            </>
          ) : (
            view.text || t("The text of this page is not saved.")
          )}
        </pre>
      ) : (
        <div className="sheet" style={{ width: `${zoom}%` }}>
          {view && (
            // The picture is drawn by our own server, so the image optimizer has nothing to add.
            // eslint-disable-next-line @next/next/no-img-element
            <img
              ref={check}
              src={address}
              alt={t("Page {0} of {1}", place.page, view.label)}
              onLoad={() => setPicture("ready")}
              onError={() => setPicture("failed")}
            />
          )}
          {picture === "ready" &&
            view?.marks.map(({ box: [left, top, right, bottom] }, index) => (
              <span
                key={index}
                data-mark
                className="quote-mark"
                style={{
                  left: `${left * 100}%`,
                  top: `${top * 100}%`,
                  width: `${(right - left) * 100}%`,
                  height: `${(bottom - top) * 100}%`,
                }}
              />
            ))}
        </div>
      )}
      {shown && place.quote && !(asText ? parts : view?.marks.length) && (
        <p className="desk-note">
          {t("The exact words could not be marked on this page, for example because it is a scan.")}
        </p>
      )}
    </div>
  );
}
