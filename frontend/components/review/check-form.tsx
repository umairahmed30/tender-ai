"use client";

import { Check as CheckIcon, MailCheck, PenLine, Undo2, UserCheck } from "lucide-react";

import { useT } from "#i18n";
import { RESULTS } from "@/lib/checks";
import { formatDate } from "@/lib/format";
import { usePerson } from "@/lib/person";
import type { Check } from "@/lib/types";

/** A note that is being written. It is kept while a person looks at another rule. */
export interface Draft {
  kind: "wrong" | "settled";
  text: string;
}

interface Props {
  check: Check | null;
  /** The documents and the notice disagree, and nobody has settled it. */
  conflict: boolean;
  busy: boolean;
  /** Typed here until the first check saves it for this browser. */
  name: string;
  onName: (name: string) => void;
  error: string;
  draft: Draft | null;
  onDraft: (draft: Draft | null) => void;
  onSave: (result: Check["result"], note?: string) => void;
  onTakeBack: () => void;
}

/** Decide about one finding after reading the page beside it. */
export function CheckForm({ check, conflict, busy, name, onName, error, draft, onDraft, onSave, onTakeBack }: Props) {
  const t = useT();
  const person = usePerson();
  const noting = draft?.kind;
  const answered = <Answered busy={busy} onClick={() => onDraft({ kind: "settled", text: "" })} />;

  return (
    <div className="check-form">
      {check && !noting && (
        <>
          <p className="check-done" data-result={check.result}>
            <UserCheck aria-hidden="true" />
            <span>
              {t(RESULTS[check.result].done)}
              {check.person && t(" by {0}", check.person)}, {formatDate(t, check.at.slice(0, 10))}
            </span>
          </p>
          {check.note && <p className="check-note">{check.note}</p>}
          <div className="button-row">
            {conflict && answered}
            <button type="button" className="button" disabled={busy} onClick={onTakeBack}>
              <Undo2 aria-hidden="true" />
              {t("Take back")}
            </button>
          </div>
        </>
      )}
      {!check && !person && (
        <label className="check-name">
          {t("Your name, for the history")}
          <input
            type="text"
            maxLength={60}
            autoComplete="name"
            placeholder={t("Optional")}
            value={name}
            onChange={(event) => onName(event.target.value)}
          />
        </label>
      )}
      {!check && !noting && (
        <div className="button-row">
          <button type="button" className="button primary" disabled={busy} onClick={() => onSave("verified")}>
            <CheckIcon aria-hidden="true" />
            {busy ? t("Saving…") : t("Mark as verified")}
          </button>
          <button type="button" className="button" disabled={busy} onClick={() => onDraft({ kind: "wrong", text: "" })}>
            <PenLine aria-hidden="true" />
            {t("Something is wrong")}
          </button>
          {conflict && answered}
        </div>
      )}
      {draft && noting && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!busy) onSave(noting, draft.text);
          }}
        >
          <label className="check-name">
            {noting === "wrong" ? t("What does the document really say?") : t("What did the buyer answer?")}
            <textarea
              rows={3}
              maxLength={2000}
              required
              autoFocus
              value={draft.text}
              onChange={(event) => onDraft({ kind: noting, text: event.target.value })}
            />
          </label>
          <div className="button-row">
            <button type="submit" className="button primary" disabled={busy || !draft.text.trim()}>
              {busy ? t("Saving…") : noting === "wrong" ? t("Mark as wrong") : t("Save the answer")}
            </button>
            <button type="button" className="button" disabled={busy} onClick={() => onDraft(null)}>
              {t("Cancel")}
            </button>
          </div>
        </form>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

function Answered({ busy, onClick }: { busy: boolean; onClick: () => void }) {
  const t = useT();
  return (
    <button type="button" className="button" disabled={busy} onClick={onClick}>
      <MailCheck aria-hidden="true" />
      {t("The buyer answered")}
    </button>
  );
}
