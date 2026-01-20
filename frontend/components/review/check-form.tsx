"use client";

import { Check as CheckIcon, MailCheck, PenLine, Undo2, UserCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { RESULTS } from "@/lib/checks";
import { formatDate } from "@/lib/format";
import { setPersonName, usePerson } from "@/lib/person";
import { call } from "@/lib/post";
import type { Check } from "@/lib/types";

interface Props {
  tenderId: string;
  finding: string;
  check: Check | null;
  /** The documents and the notice disagree, and nobody has settled it. */
  conflict: boolean;
}

/** Decide about one finding after reading the page beside it. */
export function CheckForm({ tenderId, finding, check, conflict }: Props) {
  const router = useRouter();
  const person = usePerson();
  const [name, setName] = useState("");
  const [noting, setNoting] = useState<"wrong" | "settled" | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, start] = useTransition();
  const address = `/api/tenders/${encodeURIComponent(tenderId)}/checks/${finding}`;

  function send(init: RequestInit) {
    setError("");
    if (!person && name.trim()) setPersonName(name);
    start(async () => {
      try {
        await call(address, init);
        setNoting(null);
        setNote("");
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  const save = (result: Check["result"], text = "") =>
    send({
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ result, note: text }),
    });

  return (
    <div className="check-form">
      {check && !noting && (
        <>
          <p className="check-done" data-result={check.result}>
            <UserCheck aria-hidden="true" />
            <span>
              {RESULTS[check.result].done}
              {check.person && ` by ${check.person}`}, {formatDate(check.at.slice(0, 10))}
            </span>
          </p>
          {check.note && <p className="check-note">{check.note}</p>}
          <div className="button-row">
            {conflict && <Answered busy={busy} onClick={() => setNoting("settled")} />}
            <button type="button" className="button" disabled={busy} onClick={() => send({ method: "DELETE" })}>
              <Undo2 aria-hidden="true" />
              Take back
            </button>
          </div>
        </>
      )}
      {!check && !person && (
        <label className="check-name">
          Your name, for the history
          <input
            type="text"
            maxLength={60}
            autoComplete="name"
            placeholder="Optional"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
      )}
      {!check && !noting && (
        <div className="button-row">
          <button type="button" className="button primary" disabled={busy} onClick={() => save("verified")}>
            <CheckIcon aria-hidden="true" />
            {busy ? "Saving…" : "Mark as verified"}
          </button>
          <button type="button" className="button" disabled={busy} onClick={() => setNoting("wrong")}>
            <PenLine aria-hidden="true" />
            Something is wrong
          </button>
          {conflict && <Answered busy={busy} onClick={() => setNoting("settled")} />}
        </div>
      )}
      {noting && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            save(noting, note);
          }}
        >
          <label className="check-name">
            {noting === "wrong" ? "What does the document really say?" : "What did the buyer answer?"}
            <textarea
              rows={3}
              maxLength={2000}
              required
              autoFocus
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </label>
          <div className="button-row">
            <button type="submit" className="button primary" disabled={busy || !note.trim()}>
              {busy ? "Saving…" : noting === "wrong" ? "Mark as wrong" : "Save the answer"}
            </button>
            <button type="button" className="button" onClick={() => setNoting(null)}>
              Cancel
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
  return (
    <button type="button" className="button" disabled={busy} onClick={onClick}>
      <MailCheck aria-hidden="true" />
      The buyer answered
    </button>
  );
}
