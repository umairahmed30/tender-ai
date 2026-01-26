"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";

import { rich, useT } from "#i18n";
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

/** Confirm or correct one answer of the answer key. */
export function LabelCheck({ label }: { label: LabelQuestion }) {
  const t = useT();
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
    if (value === null) return setError(t("Write it like this: {0}", t(FORMS[form].example ?? "")));
    if (!/^[1-9]\d{0,3}$/.test(page.trim())) return setError(t("Enter the page number where it is written."));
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
          {t("Question {0} of {1}, {2} answered", label.number, label.total, label.checked)}
        </p>
        <h1>{t(field.question)}</h1>
        <p className="label-tender">
          <Link href={`/tenders/${encodeURIComponent(label.tender_id)}`} target="_blank" lang="it">
            {splitTitle(label.title, label.buyer).name}
          </Link>
          <span className="muted small">{tidyName(label.buyer)}</span>
        </p>

        <div className="label-draft">
          <span className="muted small">{corrected ? t("Your answer") : t("The draft says")}</span>
          <strong>{describeLabel(t, label.field, label.value)}</strong>
          {label.page && <span>{t("Page {0}", label.page)}</span>}
          {label.quote && !corrected && <q lang="it">{label.quote}</q>}
          {label.quote_en && !corrected && t.lang === "en" && (
            <span className="label-english">
              <span className="muted small">{t("In English")}</span> {label.quote_en}
            </span>
          )}
          {corrected && (
            <span className="muted small">
              {t("The draft said: {0}", describeLabel(t, label.field, label.check?.draft?.[0] ?? null))}
            </span>
          )}
        </div>
        {label.unclear && !label.check && (
          <p className="notice warn">
            <strong>{t("Ask an Italian speaker.")}</strong> {label.unclear}.
          </p>
        )}
        {label.check && <p className="hint">{t("{0}. You can answer again.", t(ANSWERED[label.check.result]))}</p>}
        {label.value === null && !label.check && (
          <p className="hint">
            {t("Look through the pages on the right. If none of them gives a rule, press “Correct”.")}
          </p>
        )}
        <p className="hint">{rich(t, "Look for: {0}", <span lang="it">{field.words}</span>)}</p>
        {field.hint && <p className="hint">{t(field.hint)}</p>}
        {label.notes && (
          <details>
            <summary>{t("Notes on this tender")}</summary>
            <p className="hint">{label.notes}</p>
          </details>
        )}

        {fixing ? (
          <form className="label-fix" onSubmit={correct}>
            <label className="field-label" htmlFor="fix-form">
              {t("What does the document say?")}
            </label>
            <select id="fix-form" value={form} onChange={(event) => setForm(event.target.value as Form)}>
              {field.forms.map((key) => (
                <option key={key} value={key}>
                  {t(FORMS[key].name)}
                </option>
              ))}
            </select>
            {needsText && (
              <input
                type="text"
                aria-label={t(FORMS[form].name)}
                placeholder={t("e.g. {0}", t(t(FORMS[form].example ?? "")))}
                autoComplete="off"
                autoFocus
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            )}
            {needsPage && (
              <div className="amount-row">
                <label htmlFor="fix-page">{t("Page")}</label>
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
                {t("Save my answer")}
              </button>
              <button type="button" className="button" onClick={() => setFixing(false)}>
                {t("Cancel")}
              </button>
            </div>
          </form>
        ) : (
          <div className="label-answers">
            <button type="button" className="button primary" disabled={busy} onClick={() => answer("correct")}>
              {corrected ? t("The draft was right") : t("Correct")} <kbd>1</kbd>
            </button>
            <button type="button" className="button" disabled={busy} onClick={() => setFixing(true)}>
              {rich(t, "Wrong {0}", <kbd>2</kbd>)}
            </button>
            <button type="button" className="button" disabled={busy} onClick={() => answer("unsure")}>
              {rich(t, "Not sure {0}", <kbd>3</kbd>)}
            </button>
          </div>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <nav className="label-nav">
          {label.previous && <Link href={labelAddress(label.previous)}>{t("← Previous")}</Link>}
          <Link href="/labels">{t("All labels")}</Link>
        </nav>
      </section>

      <section className="label-pages">
        {place ? (
          <>
            <div className="place-list" role="group" aria-label={t("Pages to look at")}>
              {label.places.map((item, index) => (
                <button
                  key={`${item.name}-${item.page}`}
                  type="button"
                  className="place"
                  aria-pressed={index === shown}
                  title={item.label}
                  onClick={() => setShown(index)}
                >
                  {t("Page {0}", item.page)}
                  <span>
                    {t("File {0}", files.indexOf(item.name) + 1)}
                    {item.named && t(", from the draft")}
                  </span>
                </button>
              ))}
            </div>
            <p className="hint">
              {rich(
                t,
                "File {0} is {1}. {2} is the value, {3} are words about it.",
                files.indexOf(place.name) + 1,
                place.label,
                <strong className="legend value">{t("Orange")}</strong>,
                <strong className="legend">{t("yellow")}</strong>,
              )}
            </p>
            <PagePicture key={`${place.name}-${place.page}`} link={label} place={place} />
          </>
        ) : (
          <div className="empty-state">
            <h2>{t("No page found")}</h2>
            <p>{t("None of the saved pages has words about this. Open the tender to see its documents.")}</p>
          </div>
        )}
      </section>
    </div>
  );
}
