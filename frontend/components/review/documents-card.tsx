"use client";

import { BookOpen, ExternalLink, FileText } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { DropFiles } from "@/components/review/drop-files";
import { formatCount } from "@/lib/format";
import { call, post } from "@/lib/post";
import { MISSING } from "@/lib/missing";
import type { TenderDetail, TenderDocument } from "@/lib/types";
import { usePolling } from "@/lib/use-polling";

interface Props {
  tender: TenderDetail;
  opened?: string;
  onOpen: (name: string) => void;
}

export function DocumentsCard({ tender, opened, onOpen }: Props) {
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
    if (!window.confirm(`Remove ${file.label} from this tender?`)) return;
    void change(() => call(`${address}/${encodeURIComponent(file.name)}`, { method: "DELETE" }));
  }

  const notices = [...messages, ...tender.reading_problems];
  return (
    <section className="documents">
      <header className="split-head">
        <h1>Files</h1>
        <p className="hint">
          {tender.document_count
            ? "The saved files may be incomplete, so check the buyer page for later notices."
            : "Only the public notice is saved."}
        </p>
        {tender.missing && (
          <div className="notice missing">
            <p>
              <strong>{MISSING[tender.missing].name}.</strong> {MISSING[tender.missing].help}
            </p>
            {page && (
              <a className="button" href={page} target="_blank" rel="noopener noreferrer">
                Open buyer page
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
                  {file.added_by_hand && " added by you"}
                </span>
              </span>
              <span className="hint file-side">
                {file.pages > 0 && `${formatCount(file.pages)} ${file.pages === 1 ? "page" : "pages"}`}
                {file.pages === 0 && (tender.reading ? "Reading…" : "Not read yet")}
                {file.added_by_hand && (
                  <button
                    type="button"
                    className="link-button"
                    aria-label={`Remove ${file.label}`}
                    disabled={refreshing}
                    onClick={() => remove(file)}
                  >
                    Remove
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
            Reading the documents. Scanned pages can take a few minutes. You can leave this page.
          </p>
        )}
        {!tender.reading && tender.unread_documents > 0 && (
          <p className="notice">
            {tender.unread_documents === 1 ? "One document is" : `${tender.unread_documents} documents are`} not read
            yet.{" "}
            <button type="button" className="link-button" onClick={() => change(() => post(`${address}/read`, {}))}>
              Read now
            </button>
          </p>
        )}
        {notices.length > 0 && (
          <ul className="notice warn">
            {notices.map((text, index) => (
              <li key={index}>{text}</li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
