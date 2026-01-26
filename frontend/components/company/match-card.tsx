import { Check, CircleHelp, type LucideIcon, TriangleAlert, X } from "lucide-react";

import { useT } from "#i18n";
import { TenderRow } from "@/components/tenders/tender-row";
import { reasons } from "@/lib/reasons";
import type { Match, Status } from "@/lib/types";

const MARKS: Record<Status, { mark: LucideIcon; word: string }> = {
  pass: { mark: Check, word: "Yes" },
  fail: { mark: X, word: "No" },
  review: { mark: TriangleAlert, word: "Check" },
  unknown: { mark: CircleHelp, word: "Not known" },
  not_applicable: { mark: CircleHelp, word: "Not known" },
};

/** One tender in the results, with the reasons why it fits or not. */
export function MatchCard({ match }: { match: Match }) {
  const t = useT();
  return (
    <TenderRow
      id={match.tender_id}
      title={match.title}
      buyer={match.buyer}
      deadline={match.deadline_at || match.deadline}
      value={match.estimated_value}
      currency={match.currency}
      documents={match.documents}
      addedAt={match.added_at}
      bidStatus={match.bid_status}
      kind={match.kind}
    >
      <ul className="points">
        {reasons(t, match).map(({ status, text }, index) => {
          const Icon = MARKS[status].mark;
          return (
            <li key={index} className={`point point-${status}`}>
              <Icon aria-hidden="true" />
              <p>
                <span className="sr-only">{t(MARKS[status].word)}: </span>
                {text}
              </p>
            </li>
          );
        })}
      </ul>
    </TenderRow>
  );
}
