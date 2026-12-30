"use client";

import { CircleCheck, CircleDashed, CircleX, Crosshair, Download, type LucideIcon, TriangleAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useEffectEvent, useRef, useState, useTransition } from "react";

import { rich, useT } from "#i18n";
import { CheckForm, type Draft } from "@/components/review/check-form";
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
import { setPersonName, usePerson } from "@/lib/person";
import { call } from "@/lib/post";
import { checkRequest, isShown, neighbor, nextToCheck, type Show, shortcut, undoRequest } from "@/lib/review";
import type { Check, Place, TenderDetail } from "@/lib/types";

const placeOf = ({ document, page, excerpt }: Finding): Place => ({ document, page, quote: excerpt });

function focusRule(key: string) {
  const button = document.getElementById(`rule-${key}`);
  button?.focus({ preventScroll: true });
  button?.closest(".rule")?.scrollIntoView({ block: "nearest" });
}

function StatusBadge({ item }: { item: Finding }) {
  const t = useT();
  let look: [LucideIcon, string, string] = [CircleDashed, "open", t("To check")];
  if (isOpenConflict(item)) look = [TriangleAlert, "conflict", t("Conflict")];
  else if (item.check?.result === "wrong") look = [CircleX, "wrong", RESULTS.wrong.badge];
  else if (item.check) look = [CircleCheck, "verified", t(RESULTS[item.check.result].badge)];
  const [Icon, state, name] = look;
  return (
    <span className="badge" data-state={state}>
      <Icon aria-hidden="true" />
      {name}
    </span>
  );
}

/** Each fact and rule beside the page that states it, to be checked by a person. */
export function RequirementsView({ tender, first, page }: { tender: TenderDetail; first?: string; page?: Place }) {
  const t = useT();
  const groups = findingGroups(tender);
  const all = groups.flatMap((group) => group.items).filter((item) => item.key);
  const opened = all.find((item) => item.key === first) ?? all.find((item) => !item.check) ?? all[0];
  const [chosen, setChosen] = useState(opened?.key);
  const [place, setPlace] = useState<Place | null>(page ?? (opened ? placeOf(opened) : null));
  const [show, setShow] = useState<Show>("all");
  const [drafts, setDrafts] = useState<Record<string, Draft | null>>({});
  const [error, setError] = useState<{ key: string; text: string } | null>(null);
  const [last, setLast] = useState<{ item: Finding; text: string; undone?: boolean } | null>(null);
  const [busy, start] = useTransition();
  const person = usePerson();
  const [name, setName] = useState("");
  const router = useRouter();
  const pane = useRef<HTMLDivElement>(null);
  const { total, checked } = tender.progress;
  const filters: [Show, string][] = [
    ["all", t("All {0}", total)],
    ["open", t("To check {0}", total - checked)],
    ["done", t("Checked {0}", checked)],
  ];
  const wanted = (item: Finding) => isShown(item, show, chosen);
  const current = all.find((item) => item.key === chosen);

  function choose(item: Finding) {
    setChosen(item.key);
    setPlace(placeOf(item));
    // On a phone the document is below the list.
    if (window.matchMedia("(max-width: 60rem)").matches)
      requestAnimationFrame(() => pane.current?.scrollIntoView({ block: "start" }));
  }

  /** Choose a rule from the keyboard or after a check: the list moves to it, not to the document. */
  function goTo(item: Finding) {
    setChosen(item.key);
    setPlace(placeOf(item));
    // The row opens first, and then takes the focus.
    requestAnimationFrame(() => focusRule(item.key));
  }

  /** Save a change. Only when it worked does the list move on. */
  function send(item: Finding, request: RequestInit, done: () => void) {
    if (busy) return;
    setError(null);
    if (!person && name.trim()) setPersonName(name);
    start(async () => {
      try {
        await call(`/api/tenders/${encodeURIComponent(tender.tender_id)}/checks/${item.key}`, request);
        start(() => {
          setDrafts((before) => ({ ...before, [item.key]: null }));
          done();
          router.refresh();
        });
      } catch (problem) {
        setError({ key: item.key, text: (problem as Error).message });
      }
    });
  }

  function save(item: Finding, result: Check["result"], note = "") {
    send(item, checkRequest(result, note), () => {
      setLast({ item, text: `${t(RESULTS[result].done)}: ${t(item.title)}` });
      const next = nextToCheck(all, item.key, show);
      if (next) goTo(next);
    });
  }

  function takeBack(item: Finding) {
    send(item, undoRequest(null), () => setLast({ item, text: t("Back to check: {0}", item.title) }));
  }

  function undo() {
    if (!last) return;
    // `item` still holds the check from before the change.
    send(last.item, undoRequest(last.item.check), () => {
      setLast({ ...last, text: t("Undone: {0}", last.item.title), undone: true });
      goTo(last.item);
    });
  }

  const onKey = useEffectEvent((event: KeyboardEvent) => {
    const action = shortcut(event);
    if (!action) return;
    if (action === "next" || action === "previous") {
      const next = neighbor(
        all.filter((item) => wanted(item)),
        chosen,
        action === "next" ? 1 : -1,
      );
      if (next) goTo(next);
    } else if (current) {
      if (action === "verify" && !current.check) save(current, "verified");
      else if (action === "wrong" && !current.check)
        setDrafts({ ...drafts, [current.key]: drafts[current.key] ?? { kind: "wrong", text: "" } });
      else if (action === "reopen" && current.check) takeBack(current);
      else return;
    } else return;
    // So the letter is not typed into a field that opens.
    event.preventDefault();
  });
  useEffect(() => {
    const listen = (event: KeyboardEvent) => onKey(event);
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, []);

  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([toCsv(t, groups)], { type: "text/csv;charset=utf-8" }));
    link.download = `requirements-${tender.tender_id}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  return (
    <div className="split">
      <div className="split-list">
        <header className="split-head">
          <div className="split-title">
            <h1>{t("Requirements")}</h1>
            <button type="button" className="button" onClick={download}>
              <Download aria-hidden="true" />
              {t("Download CSV")}
            </button>
          </div>
          <p className="hint">{t("Found automatically, so some may be missing. Read the page, then mark each one.")}</p>
        </header>
        <div className="review-bar">
          <ProgressBar progress={tender.progress} />
          <div className="segmented" role="group" aria-label={t("Show")}>
            {filters.map(([key, name]) => (
              <button key={key} type="button" aria-pressed={show === key} onClick={() => setShow(key)}>
                {name}
              </button>
            ))}
          </div>
          <div className="review-saved" role="status">
            {last && (
              <>
                <span>{last.text}</span>
                {!last.undone && (
                  <button type="button" className="link-button" disabled={busy} onClick={undo}>
                    {t("Undo")}
                  </button>
                )}
              </>
            )}
          </div>
        </div>
        <p className="hint shortcuts">
          {rich(
            t,
            "Keys: {0} next, {1} previous, {2} verified, {3} wrong, {4} back to check",
            <kbd>J</kbd>,
            <kbd>K</kbd>,
            <kbd>V</kbd>,
            <kbd>X</kbd>,
            <kbd>U</kbd>,
          )}
        </p>
        {groups.map(({ title, items, empty }) => {
          const shown = items.filter(wanted);
          if (!shown.length && (show !== "all" || !empty)) return null;
          return (
            <section key={title} aria-label={t(title)}>
              <h2 className="eyebrow">
                {t(title)} <span>{shown.length}</span>
              </h2>
              {!shown.length && <p className="hint split-none">{t(empty)}</p>}
              {shown.map((item, index) => (
                <Row
                  key={item.key || `${item.kind}-${index}`}
                  item={item}
                  chosen={Boolean(item.key) && chosen === item.key}
                  onChoose={() => choose(item)}
                  onPage={() => pane.current?.scrollIntoView({ block: "start" })}
                >
                  <CheckForm
                    key={item.key}
                    check={item.check}
                    conflict={isOpenConflict(item)}
                    busy={busy}
                    name={name}
                    onName={setName}
                    error={error?.key === item.key ? error.text : ""}
                    draft={drafts[item.key] ?? null}
                    onDraft={(draft) => setDrafts({ ...drafts, [item.key]: draft })}
                    onSave={(result, note) => save(item, result, note)}
                    onTakeBack={() => takeBack(item)}
                  />
                </Row>
              ))}
            </section>
          );
        })}
        {show !== "all" && !all.some(wanted) && (
          <p className="hint split-none">
            {show === "open" ? t("Everything is checked.") : t("Nothing is checked yet.")}
          </p>
        )}
        {show !== "open" && tender.outdated.length > 0 && (
          <section aria-label={t("Outdated checks")}>
            <h2 className="eyebrow">{rich(t, "Outdated checks {0}", <span>{tender.outdated.length}</span>)}</h2>
            <p className="hint split-none">
              {t(
                "These were checked, but the documents or the official notice changed since. Look for a new version above.",
              )}
            </p>
            {tender.outdated.map((check) => (
              <article key={`${t(check.title)}-${check.detail}-${check.at}`} className="rule old">
                <h3>{t(check.title)}</h3>
                <p className="rule-value">{showValue(t, "", check.detail)}</p>
                <p className="hint">
                  {t(RESULTS[check.result].done)}
                  {check.person && t(" by {0}", check.person)}, {formatDate(t, check.at.slice(0, 10))}. {check.source},{" "}
                  {t("p. {0}", check.page)}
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
          onBack={() => chosen && focusRule(chosen)}
          empty={t("The page behind a rule appears here.")}
        />
      </div>
    </div>
  );
}

interface RowProps {
  item: Finding;
  chosen: boolean;
  onChoose: () => void;
  /** On a phone: show the page behind this rule again. */
  onPage: () => void;
  children: React.ReactNode;
}

function Row({ item, chosen, onChoose, onPage, children }: RowProps) {
  const t = useT();
  const official = item.official && showValue(t, item.kind, item.official);
  if (!item.key) {
    return (
      <article className="rule">
        <h3>{t(item.title)}</h3>
        <p className="rule-value">{official ?? t("Not stated")}</p>
        <p className="hint">
          {official ? t("From the official notice. Not found in the documents.") : t(STATES.missing)}
        </p>
      </article>
    );
  }
  return (
    <article className="rule" data-on={chosen}>
      <div className="rule-head">
        <h3>
          <button type="button" id={`rule-${item.key}`} aria-expanded={chosen} onClick={onChoose}>
            {t(item.title)}
          </button>
        </h3>
        <StatusBadge item={item} />
      </div>
      <p className="rule-value">{showValue(t, item.kind, item.detail)}</p>
      {item.state && (
        <p className="fact-state" data-conflict={isOpenConflict(item)}>
          {t(STATES[item.state])}
          {isConflict(item) && official && <>{rich(t, ", which says {0}", <strong>{official}</strong>)}</>}
        </p>
      )}
      {item.unclear && (
        <p className="fact-state" data-conflict="true">
          {t("Other pages say something else, or this is for some lots only. Read each page.")}
        </p>
      )}
      {Boolean(item.others?.length) && (
        <p className="fact-state" data-conflict="true">
          {t(
            "The documents also give {0}. Check which one is right.",
            item
              .others!.map((other) => `${showValue(t, item.kind, other.value)} (${t("p. {0}", other.page)})`)
              .join(", "),
          )}
        </p>
      )}
      <span className="cite">
        <Crosshair aria-hidden="true" />
        <span>{item.source}</span> {t("p. {0}", item.page)}
      </span>
      {chosen && (
        <div className="rule-more">
          <blockquote lang="it">{item.excerpt}</blockquote>
          <button type="button" className="link-button to-page" onClick={onPage}>
            {t("Show the page")}
          </button>
          {children}
        </div>
      )}
    </article>
  );
}
