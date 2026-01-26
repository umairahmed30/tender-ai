"use client";

import { Bookmark, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { useT } from "#i18n";
import { announce } from "@/lib/announce";
import { call, post } from "@/lib/post";
import type { SavedSearch } from "@/lib/types";

interface Props {
  searches: SavedSearch[];
  /** The filters that are on now, or "" for none. */
  query: string;
  /** A name to start from. */
  name: string;
}

/** Searches that were kept under a name, and a way to keep the current one. */
export function SavedSearches({ searches, query, name }: Props) {
  const t = useT();
  const router = useRouter();
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, start] = useTransition();
  const current = searches.find((search) => search.query === query);

  function run(action: () => Promise<unknown>, message: string) {
    setError("");
    start(async () => {
      try {
        await action();
        setDraft(null);
        announce(message);
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  if (!searches.length && !query) return null;
  return (
    <div className="saved-searches">
      {searches.length > 0 && (
        <nav aria-label={t("Saved searches")}>
          <ul>
            {searches.map((search) => (
              <li key={search.id} data-on={search === current}>
                <Link href={`/tenders?${search.query}`} aria-current={search === current ? "true" : undefined}>
                  <Bookmark aria-hidden="true" />
                  <span>{search.name}</span>
                </Link>
                <button
                  type="button"
                  aria-label={t("Delete the search {0}", search.name)}
                  disabled={busy}
                  onClick={() => {
                    if (window.confirm(t("Delete the search “{0}”?", search.name)))
                      run(() => call(`/api/searches/${search.id}`, { method: "DELETE" }), t("Search deleted"));
                  }}
                >
                  <X aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </nav>
      )}
      {query && !current && draft === null && (
        <button type="button" className="link-button" onClick={() => setDraft(name)}>
          {t("Save this search")}
        </button>
      )}
      {draft !== null && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            run(() => post("/api/searches", { name: draft, query }), t("Search saved"));
          }}
        >
          <input
            type="text"
            aria-label={t("Name of the search")}
            maxLength={80}
            autoFocus
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
          <button type="submit" className="button primary" disabled={busy || !draft.trim()}>
            {busy ? t("Saving…") : t("Save")}
          </button>
          <button type="button" className="button" disabled={busy} onClick={() => setDraft(null)}>
            {t("Cancel")}
          </button>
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
