"use client";

import { Crosshair, Send } from "lucide-react";
import { useState } from "react";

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

export function AskForm({ tenderId, documents, onOpen }: Props) {
  const [text, setText] = useState("");
  const [asked, setAsked] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);

  const nameOf = (source: string) =>
    documents.find((file) => file.name === fileName(source))?.label ?? fileName(source);

  async function ask(question: string) {
    if (!question || busy) return;
    setText(question);
    setAsked(question);
    setBusy(true);
    setError("");
    setAnswer(null);
    try {
      const found = await post<Answer>(`/api/tenders/${encodeURIComponent(tenderId)}/questions`, { question });
      setAnswer(found);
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
          Your question
        </label>
        <input
          id="question"
          type="text"
          maxLength={1000}
          required
          autoComplete="off"
          placeholder="Ask in English or Italian"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" className="button primary" disabled={busy}>
          <Send aria-hidden="true" />
          {busy ? "Searching…" : "Ask"}
        </button>
      </form>
      {!asked && (
        <ul className="examples" aria-label="Examples">
          {EXAMPLES.map((example) => (
            <li key={example}>
              <button type="button" onClick={() => void ask(example)}>
                {example}
              </button>
            </li>
          ))}
        </ul>
      )}
      <div aria-live="polite">
        {error && <p className="error">{error}</p>}
        {busy && <p className="hint">Reading the documents…</p>}
        {answer && (
          <div className="answer-panel">
            <h2>{asked}</h2>
            {answer.low_confidence && <span className="tag moved">Not sure</span>}
            <p className="answer-text">{answer.answer}</p>
            {answer.citations.length > 0 && (
              <ul className="citation-list">
                {answer.citations.map((citation, index) => (
                  <li key={index} className="citation">
                    <button type="button" className="cite" onClick={() => onOpen(placeOf(citation), true)}>
                      <Crosshair aria-hidden="true" />
                      <span>{nameOf(citation.source)}</span> p. {citation.page}
                    </button>
                    <blockquote lang="it">{citation.excerpt}</blockquote>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </>
  );
}

const placeOf = ({ source, page, excerpt }: Answer["citations"][number]): Place => ({
  document: fileName(source),
  page,
  quote: excerpt,
});
