"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { rich, useT } from "#i18n";
import { Ledger } from "@/components/ui/ledger";
import { MatchCard } from "@/components/company/match-card";
import { toProfile } from "@/lib/company";
import { useCompany } from "@/lib/company-store";
import { post } from "@/lib/post";
import type { Catalogue, Match, MatchResponse, Profile } from "@/lib/types";

const SHOWN = 8;

/** New tenders that fit the saved company form. */
export function NewMatches({ since, catalogue }: { since: string; catalogue: Catalogue }) {
  const t = useT();
  const { form } = useCompany();
  const [result, setResult] = useState<{ matches: Match[] } | { error: string } | null>(null);

  let body = "";
  let problem = "";
  try {
    const profile: Profile = toProfile(t, form, catalogue);
    body = JSON.stringify({ profile, decisions: ["shortlist", "review"], limit: 0 });
  } catch (error) {
    problem = (error as Error).message;
  }

  useEffect(() => {
    if (!body) return;
    let current = true;
    post<MatchResponse>("/api/match", JSON.parse(body))
      .then(({ results }) => ({ matches: results.filter((match) => (match.added_at ?? "") >= since) }))
      .catch((error: Error) => ({ error: error.message }))
      .then((next) => current && setResult(next));
    return () => {
      current = false;
    };
  }, [body, since]);

  if (problem) {
    const started = form.services.length > 0 || form.words.trim();
    return (
      <p className="hint">
        {started ? problem : t("Tell us what your company does to see the new tenders that fit it.")}{" "}
        <Link href="/company">{t("Fill in the form")}</Link>
      </p>
    );
  }
  if (!result) return <p className="hint">{t("Searching…")}</p>;
  if ("error" in result) return <p className="error">{result.error}</p>;
  if (!result.matches.length) {
    return (
      <p className="hint">
        {rich(
          t,
          "No new tenders fit your company in this period. {0}",
          <Link href="/company">{t("See all that fit")}</Link>,
        )}
      </p>
    );
  }
  return (
    <Ledger>
      {result.matches.slice(0, SHOWN).map((match) => (
        <MatchCard key={match.tender_id} match={match} />
      ))}
      {result.matches.length > SHOWN && (
        <p className="hint">
          {t("Showing the best {0} of {1}.", SHOWN, result.matches.length)}{" "}
          <Link href="/company">{t("See all that fit")}</Link>
        </p>
      )}
    </Ledger>
  );
}
