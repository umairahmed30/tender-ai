"use client";

import { ExternalLink, FolderCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useT } from "#i18n";
import { DropFiles } from "@/components/review/drop-files";
import { NoticeId } from "@/components/tenders/notice-id";
import { Due } from "@/components/ui/due";
import { STATUS_NAMES } from "@/lib/bids";
import { MISSING } from "@/lib/missing";
import { splitTitle, tidyName } from "@/lib/titles";
import type { MissingDocuments, UploadResult } from "@/lib/types";

/** A tender without documents: why, where to get them, and a place to drop them. */
export function MissingRow({ item }: { item: MissingDocuments }) {
  const t = useT();
  const [added, setAdded] = useState<UploadResult>({ saved: [], notes: [] });
  const href = `/tenders/${encodeURIComponent(item.tender_id)}`;
  const reason = MISSING[item.kind];
  const count = added.saved.length;
  return (
    <article className="row missing-row">
      <Due value={item.deadline} />
      <div className="row-main">
        <h3 title={item.title ?? undefined}>
          <Link href={href} prefetch={false} lang="it">
            {splitTitle(item.title, item.buyer).name}
          </Link>
        </h3>
        <p className="row-buyer">
          {tidyName(item.buyer ?? "")}
          <NoticeId id={item.tender_id} />
        </p>
        <p className="row-meta">
          {item.bid_status && <span className={`tag bid-${item.bid_status}`}>{t(STATUS_NAMES[item.bid_status])}</span>}
          <span>
            <strong>{t(reason.name)}.</strong> {t(reason.help)}
          </span>
        </p>
        <div aria-live="polite">
          {count > 0 && (
            <p className="notice good">
              <FolderCheck aria-hidden="true" />
              {count === 1 ? t("1 file added.") : t("{0} files added.", count)}{" "}
              <Link href={`${href}/files`}>{t("Open the files")}</Link>
            </p>
          )}
          {added.notes.length > 0 && (
            <ul className="notice warn">
              {added.notes.map((text, index) => (
                <li key={index}>{text}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <div className="missing-actions">
        {item.page && (
          <a className="button" href={item.page} target="_blank" rel="noopener noreferrer">
            {t("Open buyer page")}
            <ExternalLink aria-hidden="true" />
          </a>
        )}
        <DropFiles
          tenderId={item.tender_id}
          small
          onDone={({ saved, notes }) => setAdded(({ saved: before }) => ({ saved: [...before, ...saved], notes }))}
        />
      </div>
    </article>
  );
}
