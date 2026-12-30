"use client";

import { Copy, Crosshair, LoaderCircle, Send, TriangleAlert } from "lucide-react";
import { useState } from "react";

import { useT } from "#i18n";
import { announce } from "@/lib/announce";
import { answersOf, answerText, type Asked, keepAnswer } from "@/lib/answers";
import { post } from "@/lib/post";
import { fileName } from "@/lib/quote";
import type { Answer, Place, TenderDocument } from "@/lib/types";

const EXAMPLES = [
  "Is a site visit required?",
  "What turnover must a bidder have?",
  "What is the penalty for each day of delay?",
  "How long is the contract?",
];

interface Props {
  tenderId: string;
  documents: TenderDocument[];
  onOpen: (place: Place, byHand: boolean) => void;
}

/** The question field with the answers of this visit below it. */
export function AskForm({ tenderId, documents, onOpen }: Props) {
  const t = useT();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [answers, setAnswers] = useState(() => answersOf(tenderId));

  const nameOf = (source: string) =>
    documents.find((file) => file.name === fileName(source))?.label ?? fileName(source);

  async function ask(question: string) {
    if (!question || busy) return;
    setText(question);
    setBusy(true);
    setError("");
    try {
      const found = await post<Answer>(`/api/tenders/${encodeURIComponent(tenderId)}/questions`, { question });
      setAnswers(keepAnswer(tenderId, question, found));
      const first = found.citations[0];
      if (first) onOpen(placeOf(first), false);
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form
        className="ask-row"
        onSubmit={(event) => {
          event.preventDefault();
          void ask(text.trim());
        }}
      >
        <label className="sr-only" htmlFor="question">
          {t("Your question")}
        </label>
        <input
          id="question"
          type="text"
          maxLength={1000}
          required
          autoComplete="off"
          placeholder={t("Ask in English or Italian")}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" className="button primary" disabled={busy}>
          {busy ? <LoaderCircle aria-hidden="true" data-spin="true" /> : <Send aria-hidden="true" />}
          {busy ? t("Searching…") : t("Ask")}
        </button>
      </form>
      {!answers.length && !busy && (
        <ul className="examples" aria-label={t("Examples")}>
          {EXAMPLES.map((example) => (
            <li key={example}>
              <button type="button" onClick={() => void ask(t(example))}>
                {t(example)}
              </button>
            </li>
          ))}
        </ul>
      )}
      {/* Only the newest answer is read aloud. */}
      <div aria-live="polite">
        {error && <p className="error">{error}</p>}
        {busy && <p className="hint">{t("Reading the documents…")}</p>}
        {answers[0] && <AnswerPanel key={answers[0].id} item={answers[0]} nameOf={nameOf} onOpen={onOpen} />}
      </div>
      {answers.length > 1 && (
        <section className="earlier">
          <h2 className="eyebrow">{t("Earlier questions")}</h2>
          {answers.slice(1).map((item) => (
            <AnswerPanel key={item.id} item={item} nameOf={nameOf} onOpen={onOpen} />
          ))}
        </section>
      )}
    </>
  );
}

interface PanelProps {
  item: Asked;
  nameOf: (source: string) => string;
  onOpen: Props["onOpen"];
}

function AnswerPanel({ item, nameOf, onOpen }: PanelProps) {
  const t = useT();
  const { question, answer } = item;
  const [failed, setFailed] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(answerText(t, item, nameOf));
      setFailed(false);
      announce(t("Answer copied with its sources"));
    } catch {
      setFailed(true);
    }
  }

  return (
    <article className="answer-panel">
      <h3>{question}</h3>
      {answer.low_confidence && (
        <span className="tag moved">
          <TriangleAlert aria-hidden="true" />
          {t("Not sure")}
        </span>
      )}
      <p className="answer-text">{t(answer.answer)}</p>
      {answer.citations.length > 0 && (
        <ul className="citation-list">
          {answer.citations.map((citation, index) => (
            <li key={index} className="citation">
              <button type="button" className="cite" onClick={() => onOpen(placeOf(citation), true)}>
                <Crosshair aria-hidden="true" />
                <span>{nameOf(citation.source)}</span> {t("p. {0}", citation.page)}
              </button>
              <blockquote lang="it">{citation.excerpt}</blockquote>
            </li>
          ))}
        </ul>
      )}
      <button type="button" className="button copy-answer" onClick={copy}>
        <Copy aria-hidden="true" />
        {t("Copy answer")}
      </button>
      {failed && (
        <p className="error" role="alert">
          {t("The browser did not allow copying. Select the text and copy it yourself.")}
        </p>
      )}
    </article>
  );
}

const placeOf = ({ source, page, excerpt }: Answer["citations"][number]): Place => ({
  document: fileName(source),
  page,
  quote: excerpt,
});
