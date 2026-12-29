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

export function MatchResults({ data, decision, count, onChange }: Props) {
  const found = data.results.filter((result) => result.decision === decision);
  const groups = (Object.keys(GROUPS) as Decision[]).filter(
    (key) => data.summary[key] || key === "shortlist" || key === "review",
  );
  return (
    <>
      <section className="match-summary" role="status">
        <h2>Tenders for {data.profile}</h2>
        <div className="segmented wide" role="group" aria-label="Kind of result">
          {groups.map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={key === decision}
              onClick={() => onChange({ decision: key, count: 20 })}
            >
              {GROUPS[key].label} <span>{formatCount(data.summary[key])}</span>
            </button>
          ))}
        </div>
        <p className="hint">
          {GROUPS[decision].about} {formatCount(data.evaluated)} saved tenders searched. Always read the buyer&apos;s
          documents before you bid.
        </p>
      </section>
      {found.length ? (
        <Ledger>
          {found.slice(0, count).map((match) => (
            <MatchCard key={match.tender_id} match={match} />
          ))}
        </Ledger>
      ) : (
        <Problem title="Nothing here">
          Try more kinds of work, more regions, or words that buyers use in titles.
        </Problem>
      )}
      {found.length > count && (
        <button type="button" className="button" onClick={() => onChange({ count: count + 20 })}>
          Show more ({formatCount(found.length - count)} left)
        </button>
      )}
    </>
  );
}
