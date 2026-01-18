"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";

import { PagePicture } from "@/components/review/page-picture";
import { describeLabel, FIELDS, type Form, FORMS, labelAddress, readAnswer } from "@/lib/labels";
import { call } from "@/lib/post";
import { splitTitle, tidyName } from "@/lib/titles";
import type { LabelQuestion, LabelResult } from "@/lib/types";

const ANSWERED: Record<LabelResult, string> = {
  correct: "You said: correct",
  corrected: "You corrected this",
  unsure: "You were not sure",
};

export function LabelCheck({ label }: { label: LabelQuestion }) {
  const router = useRouter();
  const field = FIELDS[label.field]!;
  const [shown, setShown] = useState(0);
  const [fixing, setFixing] = useState(false);
  const [form, setForm] = useState<Form>(field.forms[0]!);
  const [text, setText] = useState("");
  const [page, setPage] = useState(String(label.page ?? ""));
  const [error, setError] = useState("");
  const [busy, start] = useTransition();
  const place = label.places[shown];
  const corrected = label.check?.result === "corrected";
  const files = [...new Set(label.places.map((item) => item.name))];
  const needsPage = form !== "absent";
  const needsText = needsPage && Boolean(FORMS[form].example);

  function answer(result: LabelResult, value: string | null = null, onPage: number | null = null) {
    setError("");
    start(async () => {
      try {
        await call(`/api${labelAddress(label)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ result, value, page: onPage }),
        });
        router.push(label.next ? labelAddress(label.next) : "/labels");
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  function correct(event: React.FormEvent) {
    event.preventDefault();
    if (form === "absent") return answer("corrected");
    const value = readAnswer(form, text);
    if (value === null) return setError(`Write it like this: ${FORMS[form].example}`);
    if (!/^[1-9]\d{0,3}$/.test(page.trim())) return setError("Enter the page number where it is written.");
    answer("corrected", value, Number(page));
  }

  useEffect(() => {
    function press(event: KeyboardEvent) {
      const typing = (event.target as HTMLElement).closest("input, select, textarea");
      if (typing || busy || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === "1") answer("correct");
      if (event.key === "2") setFixing(true);
      if (event.key === "3") answer("unsure");
    }
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });

  return (
    <div className="label-layout">
      <section className="panel label-question">
        <p className="muted small">
          Question {label.number} of {label.total}, {label.checked} answered
        </p>
        <h1>{field.question}</h1>
        <p className="label-tender">
          <Link href={`/tenders/${encodeURIComponent(label.tender_id)}`} target="_blank" lang="it">
            {splitTitle(label.title, label.buyer).name}
          </Link>
          <span className="muted small">{tidyName(label.buyer)}</span>
        </p>

        <div className="label-draft">
          <span className="muted small">{corrected ? "Your answer" : "The draft says"}</span>
          <strong>{describeLabel(label.field, label.value)}</strong>
          {label.page && <span>Page {label.page}</span>}
          {label.quote && !corrected && <q lang="it">{label.quote}</q>}
          {label.quote_en && !corrected && (
            <span className="label-english">
              <span className="muted small">In English</span> {label.quote_en}
            </span>
          )}
          {corrected && (
            <span className="muted small">
              The draft said: {describeLabel(label.field, label.check?.draft?.[0] ?? null)}
            </span>
          )}
        </div>
        {label.unclear && !label.check && (
          <p className="notice warn">
            <strong>Ask an Italian speaker.</strong> {label.unclear}.
          </p>
        )}
        {label.check && <p className="hint">{ANSWERED[label.check.result]}. You can answer again.</p>}
        {label.value === null && !label.check && (
          <p className="hint">Look through the pages on the right. If none of them gives a rule, press “Correct”.</p>
        )}
        <p className="hint">
          Look for: <span lang="it">{field.words}</span>
        </p>
        {field.hint && <p className="hint">{field.hint}</p>}
        {label.notes && (
          <details>
            <summary>Notes on this tender</summary>
            <p className="hint">{label.notes}</p>
          </details>
        )}

        {fixing ? (
          <form className="label-fix" onSubmit={correct}>
            <label className="field-label" htmlFor="fix-form">
              What does the document say?
            </label>
            <select id="fix-form" value={form} onChange={(event) => setForm(event.target.value as Form)}>
              {field.forms.map((key) => (
                <option key={key} value={key}>
                  {FORMS[key].name}
                </option>
              ))}
            </select>
            {needsText && (
              <input
                type="text"
                aria-label={FORMS[form].name}
                placeholder={`e.g. ${FORMS[form].example}`}
                autoComplete="off"
                autoFocus
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            )}
            {needsPage && (
              <div className="amount-row">
                <label htmlFor="fix-page">Page</label>
                <input
                  id="fix-page"
                  type="text"
                  inputMode="numeric"
                  autoComplete="off"
                  value={page}
                  onChange={(event) => setPage(event.target.value)}
                />
              </div>
            )}
            <div className="button-row">
              <button type="submit" className="button primary" disabled={busy}>
                Save my answer
              </button>
              <button type="button" className="button" onClick={() => setFixing(false)}>
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <div className="label-answers">
            <button type="button" className="button primary" disabled={busy} onClick={() => answer("correct")}>
              {corrected ? "The draft was right" : "Correct"} <kbd>1</kbd>
            </button>
            <button type="button" className="button" disabled={busy} onClick={() => setFixing(true)}>
              Wrong <kbd>2</kbd>
            </button>
            <button type="button" className="button" disabled={busy} onClick={() => answer("unsure")}>
              Not sure <kbd>3</kbd>
            </button>
          </div>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <nav className="label-nav">
          {label.previous && <Link href={labelAddress(label.previous)}>← Previous</Link>}
          <Link href="/labels">All labels</Link>
        </nav>
      </section>

      <section className="label-pages">
        {place ? (
          <>
            <div className="place-list" role="group" aria-label="Pages to look at">
              {label.places.map((item, index) => (
                <button
                  key={`${item.name}-${item.page}`}
                  type="button"
                  className="place"
                  aria-pressed={index === shown}
                  title={item.label}
                  onClick={() => setShown(index)}
                >
                  Page {item.page}
                  <span>
                    File {files.indexOf(item.name) + 1}
                    {item.named && ", from the draft"}
                  </span>
                </button>
              ))}
            </div>
            <p className="hint">
              File {files.indexOf(place.name) + 1} is {place.label}. <strong className="legend value">Orange</strong> is
              the value, <strong className="legend">yellow</strong> are words about it.
            </p>
            <PagePicture key={`${place.name}-${place.page}`} link={label} place={place} />
          </>
        ) : (
          <div className="empty-state">
            <h2>No page found</h2>
            <p>None of the saved pages has words about this. Open the tender to see its documents.</p>
          </div>
        )}
      </section>
    </div>
  );
}
