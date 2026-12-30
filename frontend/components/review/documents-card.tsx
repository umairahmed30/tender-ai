"use client";

import { BookOpen, ExternalLink, FileText } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { useT } from "#i18n";
import { DropFiles } from "@/components/review/drop-files";
import { countOf } from "@/lib/format";
import { call, post } from "@/lib/post";
import { MISSING } from "@/lib/missing";
import type { TenderDetail, TenderDocument } from "@/lib/types";
import { usePolling } from "@/lib/use-polling";

interface Props {
  tender: TenderDetail;
  opened?: string;
  onOpen: (name: string) => void;
}

/** The saved files of a tender, with what each one is and if it was read. */
export function DocumentsCard({ tender, opened, onOpen }: Props) {
  const t = useT();
  const router = useRouter();
  const [messages, setMessages] = useState<string[]>([]);
  const [refreshing, startRefresh] = useTransition();
  const address = `/api/tenders/${encodeURIComponent(tender.tender_id)}/documents`;
  const page = tender.buyer_pages.find((link) => /^https?:\/\//i.test(link));
  usePolling(tender.reading, 3);

  async function change(action: () => Promise<unknown>) {
    setMessages([]);
    try {
      await action();
    } catch (problem) {
      setMessages([(problem as Error).message]);
    }
    startRefresh(() => router.refresh());
  }

  function remove(file: TenderDocument) {
    if (!window.confirm(t("Remove {0} from this tender?", file.label))) return;
    void change(() => call(`${address}/${encodeURIComponent(file.name)}`, { method: "DELETE" }));
  }

  const notices = [...messages, ...tender.reading_problems];
  return (
    <section className="documents">
      <header className="split-head">
        <h1>{t("Files")}</h1>
        <p className="hint">
          {tender.document_count
            ? t("The saved files may be incomplete, so check the buyer page for later notices.")
            : t("Only the public notice is saved.")}
        </p>
        {tender.missing && (
          <div className="notice missing">
            <p>
              <strong>{t(MISSING[tender.missing].name)}.</strong> {t(MISSING[tender.missing].help)}
            </p>
            {page && (
              <a className="button" href={page} target="_blank" rel="noopener noreferrer">
                {t("Open buyer page")}
                <ExternalLink aria-hidden="true" />
              </a>
            )}
          </div>
        )}
      </header>
      {tender.document_count > 0 && (
        <ul className="file-list">
          {tender.documents.map((file) => (
            <li key={file.name} data-on={file.name === opened}>
              <FileText aria-hidden="true" />
              <span className="file-name">
                {file.pages > 0 ? (
                  <button type="button" onClick={() => onOpen(file.name)}>
                    {file.label}
                  </button>
                ) : (
                  file.label
                )}
                <span className="hint">
                  <span className="code">{file.label === file.name ? file.type.toUpperCase() : file.name}</span>
                  {file.added_by_hand && t(" added by you")}
                </span>
              </span>
              <span className="hint file-side">
                {file.pages > 0 && countOf(t, file.pages, "page")}
                {file.pages === 0 && (tender.reading ? t("Reading…") : t("Not read yet"))}
                {file.added_by_hand && (
                  <button
                    type="button"
                    className="link-button"
                    aria-label={t("Remove {0}", file.label)}
                    disabled={refreshing}
                    onClick={() => remove(file)}
                  >
                    {t("Remove")}
                  </button>
                )}
                {file.pages > 0 && <BookOpen aria-hidden="true" />}
              </span>
            </li>
          ))}
        </ul>
      )}

      <DropFiles
        tenderId={tender.tender_id}
        onStart={() => setMessages([])}
        onDone={({ notes }) => {
          setMessages(notes);
          startRefresh(() => router.refresh());
        }}
      />

      <div aria-live="polite">
        {tender.reading && (
          <p className="notice">
            {t("Reading the documents. Scanned pages can take a few minutes. You can leave this page.")}
          </p>
        )}
        {!tender.reading && tender.unread_documents > 0 && (
          <p className="notice">
            {tender.unread_documents === 1
              ? t("One document is not read yet.")
              : t("{0} documents are not read yet.", tender.unread_documents)}{" "}
            <button type="button" className="link-button" onClick={() => change(() => post(`${address}/read`, {}))}>
              {t("Read now")}
            </button>
          </p>
        )}
        {notices.length > 0 && (
          <ul className="notice warn">
            {notices.map((text, index) => (
              <li key={index}>{t(text)}</li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
