"use client";

import { useCallback, useEffect, useState } from "react";

import { useT } from "#i18n";
import { labelAddress } from "@/lib/labels";
import { call } from "@/lib/post";
import type { LabelLink, LabelPlace, Mark } from "@/lib/types";

/** A document page with the value and the related words marked. Falls back to the text. */
export function PagePicture({ link, place }: { link: LabelLink; place: LabelPlace }) {
  const t = useT();
  const [marks, setMarks] = useState<Mark[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const address = `/api${labelAddress(link)}/marks?document=${encodeURIComponent(place.name)}&page=${place.page}`;

  // The picture can finish loading before this code runs, and then no event follows.
  const check = useCallback((image: HTMLImageElement | null) => {
    if (image?.complete) setState(image.naturalWidth ? "ready" : "failed");
  }, []);

  useEffect(() => {
    if (!place.image) return;
    let current = true;
    call<Mark[]>(address, { method: "GET" })
      .then((found) => current && setMarks(found))
      .catch(() => {
        // The page is still readable without marks.
      });
    return () => {
      current = false;
    };
  }, [address, place.image]);

  if (!place.image || state === "failed") {
    return <pre className="page-text">{place.text || t("The text of this page is not saved.")}</pre>;
  }
  return (
    <div className="page-picture" aria-busy={state === "loading"}>
      {/* The picture is drawn by our own server, so the image optimizer has nothing to add. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        ref={check}
        src={`/api/pages/${encodeURIComponent(link.tender_id)}/${encodeURIComponent(place.name)}/${place.page}`}
        alt={t("Page {0} of {1}", place.page, place.label)}
        onLoad={() => setState("ready")}
        onError={() => setState("failed")}
      />
      {state === "ready" &&
        marks.map(({ box: [left, top, right, bottom], value }, index) => (
          <span
            key={index}
            className={value ? "mark value" : "mark"}
            style={{
              left: `${left * 100}%`,
              top: `${top * 100}%`,
              width: `${(right - left) * 100}%`,
              height: `${(bottom - top) * 100}%`,
            }}
          />
        ))}
    </div>
  );
}
