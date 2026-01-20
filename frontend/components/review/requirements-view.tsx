"use client";

import { CircleCheck, CircleDashed, CircleX, Crosshair, Download, type LucideIcon, TriangleAlert } from "lucide-react";
import { useRef, useState } from "react";

import { CheckForm } from "@/components/review/check-form";
import { ProgressBar } from "@/components/ui/progress-bar";
import { SourcePane } from "@/components/review/source-pane";
import {
  type Finding,
  findingGroups,
  isConflict,
  isOpenConflict,
  RESULTS,
  showValue,
  STATES,
  toCsv,
} from "@/lib/checks";
import { formatDate } from "@/lib/format";
import type { Place, TenderDetail } from "@/lib/types";

type Show = "all" | "open" | "done";

const placeOf = ({ document, page, excerpt }: Finding): Place => ({ document, page, quote: excerpt });

function StatusBadge({ item }: { item: Finding }) {
  let look: [LucideIcon, string, string] = [CircleDashed, "open", "To check"];
  if (isOpenConflict(item)) look = [TriangleAlert, "conflict", "Conflict"];
  else if (item.check?.result === "wrong") look = [CircleX, "wrong", RESULTS.wrong.badge];
  else if (item.check) look = [CircleCheck, "verified", RESULTS[item.check.result].badge];
  const [Icon, state, name] = look;
  return (
    <span className="badge" data-state={state}>
      <Icon aria-hidden="true" />
      {name}
    </span>
  );
}

/** Each fact and rule beside the page that states it, to be checked by a person. */
export function RequirementsView({ tender, first }: { tender: TenderDetail; first?: string }) {
  const groups = findingGroups(tender);
  const all = groups.flatMap((group) => group.items).filter((item) => item.key);
  const start = all.find((item) => item.key === first) ?? all.find((item) => !item.check) ?? all[0];
  const [chosen, setChosen] = useState(start?.key);
  const [place, setPlace] = useState<Place | null>(start ? placeOf(start) : null);
  const [show, setShow] = useState<Show>("all");
  const pane = useRef<HTMLDivElement>(null);
  const { total, checked } = tender.progress;
  const filters: [Show, string][] = [
    ["all", `All ${total}`],
    ["open", `To check ${total - checked}`],
    ["done", `Checked ${checked}`],
  ];
  // The chosen one stays in view after its check, so the answer can be seen.
  const wanted = (item: Finding) =>
    show === "all" || (item.key && (item.key === chosen || Boolean(item.check) === (show === "done")));

  function choose(item: Finding) {
    setChosen(item.key);
    setPlace(placeOf(item));
    // On a phone the document is below the list.
    if (window.matchMedia("(max-width: 60rem)").matches) pane.current?.scrollIntoView({ block: "start" });
  }

  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([toCsv(groups)], { type: "text/csv;charset=utf-8" }));
    link.download = `requirements-${tender.tender_id}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  return (
    <div className="split">
      <div className="split-list">
        <header className="split-head">
          <div className="split-title">
            <h1>Requirements</h1>
            <button type="button" className="button" onClick={download}>
              <Download aria-hidden="true" />
              Excel list
            </button>
          </div>
          <p className="hint">Found automatically, so some may be missing. Read the page, then mark each one.</p>
          <ProgressBar progress={tender.progress} />
          <div className="segmented" role="group" aria-label="Show">
            {filters.map(([key, name]) => (
              <button key={key} type="button" aria-pressed={show === key} onClick={() => setShow(key)}>
                {name}
              </button>
            ))}
          </div>
        </header>
        {groups.map(({ title, items, empty }) => {
          const shown = items.filter(wanted);
          if (!shown.length && (show !== "all" || !empty)) return null;
          return (
            <section key={title} aria-label={title}>
              <h2 className="eyebrow">
                {title} <span>{shown.length}</span>
              </h2>
              {!shown.length && <p className="hint split-none">{empty}</p>}
              {shown.map((item, index) => (
                <Row
                  key={item.key || `${item.kind}-${index}`}
                  item={item}
                  tenderId={tender.tender_id}
                  chosen={Boolean(item.key) && chosen === item.key}
                  onChoose={() => choose(item)}
                />
              ))}
            </section>
          );
        })}
        {show !== "all" && !all.some(wanted) && (
          <p className="hint split-none">{show === "open" ? "Everything is checked." : "Nothing is checked yet."}</p>
        )}
        {show !== "open" && tender.outdated.length > 0 && (
          <section aria-label="Outdated checks">
            <h2 className="eyebrow">
              Outdated checks <span>{tender.outdated.length}</span>
            </h2>
            <p className="hint split-none">
              These were checked, but the documents or the official notice changed since. Look for a new version above.
            </p>
            {tender.outdated.map((check) => (
              <article key={`${check.title}-${check.detail}-${check.at}`} className="rule old">
                <h3>{check.title}</h3>
                <p className="rule-value">{check.detail}</p>
                <p className="hint">
                  {RESULTS[check.result].done}
                  {check.person && ` by ${check.person}`}, {formatDate(check.at.slice(0, 10))}. {check.source}, p.{" "}
                  {check.page}
                </p>
              </article>
            ))}
          </section>
        )}
      </div>
      <div ref={pane} className="split-source">
        <SourcePane
          tenderId={tender.tender_id}
          documents={tender.documents}
          place={place}
          onMove={setPlace}
          empty="The page behind a rule appears here."
        />
      </div>
    </div>
  );
}

interface RowProps {
  item: Finding;
  tenderId: string;
  chosen: boolean;
  onChoose: () => void;
}

function Row({ item, tenderId, chosen, onChoose }: RowProps) {
  const official = item.official && showValue(item.kind, item.official);
  if (!item.key) {
    return (
      <article className="rule">
        <h3>{item.title}</h3>
        <p className="rule-value">{official ?? "Not stated"}</p>
        <p className="hint">{official ? "From the official notice. Not found in the documents." : STATES.missing}</p>
      </article>
    );
  }
  return (
    <article className="rule" data-on={chosen}>
      <div className="rule-head">
        <h3>
          <button type="button" aria-expanded={chosen} onClick={onChoose}>
            {item.title}
          </button>
        </h3>
        <StatusBadge item={item} />
      </div>
      <p className="rule-value">{showValue(item.kind, item.detail)}</p>
      {item.state && (
        <p className="fact-state" data-conflict={isOpenConflict(item)}>
          {STATES[item.state]}
          {isConflict(item) && official && (
            <>
              , which says <strong>{official}</strong>
            </>
          )}
        </p>
      )}
      <span className="cite">
        <Crosshair aria-hidden="true" />
        <span>{item.source}</span> p. {item.page}
      </span>
      {chosen && (
        <div className="rule-more">
          <blockquote lang="it">{item.excerpt}</blockquote>
          <CheckForm
            key={item.key}
            tenderId={tenderId}
            finding={item.key}
            check={item.check}
            conflict={isOpenConflict(item)}
          />
        </div>
      )}
    </article>
  );
}
