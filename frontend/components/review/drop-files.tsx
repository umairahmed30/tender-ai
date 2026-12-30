"use client";

import { Upload } from "lucide-react";
import { useRef, useState } from "react";

import { useT } from "#i18n";
import { call } from "@/lib/post";
import type { UploadResult } from "@/lib/types";

const TYPES = ".pdf,.doc,.docx,.rtf,.odt,.xls,.xlsx,.ods,.csv,.txt,.xml,.p7m,.zip";
const MAX_SIZE = 100_000_000;

interface Props {
  tenderId: string;
  /** A single line for lists, instead of the large area on the tender's own page. */
  small?: boolean;
  onStart?: () => void;
  onDone: (result: UploadResult) => void;
}

/** A place to drop or choose the documents of one tender. */
export function DropFiles({ tenderId, small = false, onStart, onDone }: Props) {
  const t = useT();
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState("");
  const [over, setOver] = useState(false);

  async function upload(files: File[]) {
    if (!files.length || busy) return;
    const result: UploadResult = { saved: [], notes: [] };
    onStart?.();
    for (const [index, file] of files.entries()) {
      setBusy(files.length > 1 ? t("Adding file {0} of {1}…", index + 1, files.length) : t("Adding {0}…", file.name));
      try {
        if (file.size > MAX_SIZE) throw new Error(t("{0} is larger than 100 MB.", file.name));
        const address = `/api/tenders/${encodeURIComponent(tenderId)}/documents`;
        const { saved, notes } = await call<UploadResult>(`${address}?name=${encodeURIComponent(file.name)}`, {
          method: "POST",
          headers: { "Content-Type": "application/octet-stream" },
          body: file,
        });
        result.saved.push(...saved);
        result.notes.push(...notes);
      } catch (problem) {
        result.notes.push((problem as Error).message);
      }
    }
    setBusy("");
    onDone(result);
  }

  return (
    <div
      className="dropzone"
      data-small={small}
      data-over={over}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        void upload([...event.dataTransfer.files]);
      }}
    >
      <button type="button" className="button" disabled={Boolean(busy)} onClick={() => picker.current?.click()}>
        <Upload aria-hidden="true" />
        {busy || (small ? t("Add files") : t("Add documents"))}
      </button>
      <p className="hint">
        {small
          ? t("or drop them here")
          : t("Drop files here or choose them: PDF, Word, Excel, .p7m or ZIP, up to 100 MB each.")}
      </p>
      <input
        ref={picker}
        type="file"
        multiple
        hidden
        accept={TYPES}
        aria-label={t("Documents to add")}
        onChange={(event) => {
          const files = [...(event.target.files ?? [])];
          event.target.value = "";
          void upload(files);
        }}
      />
    </div>
  );
}
