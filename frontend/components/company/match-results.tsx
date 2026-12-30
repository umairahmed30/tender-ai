import { useT } from "#i18n";
import { Ledger } from "@/components/ui/ledger";
import { MatchCard } from "@/components/company/match-card";
import { Problem } from "@/components/ui/problem";
import { formatCount } from "@/lib/format";
import type { Decision, MatchResponse } from "@/lib/types";

const GROUPS: Record<Decision, { label: string; about: string }> = {
  shortlist: { label: "Good fit", about: "Your kind of work, still open." },
  review: { label: "Check it", about: "Could be yours, but something is unclear." },
  outside_region: { label: "Outside your regions", about: "Your kind of work, somewhere else." },
  ineligible: { label: "Turnover too low", about: "The documents ask for more than you entered." },
  expired: { label: "Closed", about: "Your kind of work, but the deadline has passed." },
};

interface Props {
  data: MatchResponse;
  decision: Decision;
  count: number;
  onChange: (change: { decision?: Decision; count?: number }) => void;
}

/** The results, one group at a time: good fit, to check, outside your regions and so on. */
export function MatchResults({ data, decision, count, onChange }: Props) {
  const t = useT();
  const found = data.results.filter((result) => result.decision === decision);
  const groups = (Object.keys(GROUPS) as Decision[]).filter(
    (key) => data.summary[key] || key === "shortlist" || key === "review",
  );
  return (
    <>
      <section className="match-summary" role="status">
        <h2>{t("Tenders for {0}", data.profile)}</h2>
        <div className="segmented wide" role="group" aria-label={t("Kind of result")}>
          {groups.map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={key === decision}
              onClick={() => onChange({ decision: key, count: 20 })}
            >
              {t(GROUPS[key].label)} <span>{formatCount(t, data.summary[key])}</span>
            </button>
          ))}
        </div>
        <p className="hint">
          {t(GROUPS[decision].about)}{" "}
          {t(
            "{0} saved tenders searched. Always read the buyer's documents before you bid.",
            formatCount(t, data.evaluated),
          )}
        </p>
      </section>
      {found.length ? (
        <Ledger>
          {found.slice(0, count).map((match) => (
            <MatchCard key={match.tender_id} match={match} />
          ))}
        </Ledger>
      ) : (
        <Problem title={t("Nothing here")}>
          {t("Try more kinds of work, more regions, or words that buyers use in titles.")}
        </Problem>
      )}
      {found.length > count && (
        <button type="button" className="button" onClick={() => onChange({ count: count + 20 })}>
          {t("Show more ({0} left)", formatCount(t, found.length - count))}
        </button>
      )}
    </>
  );
}
