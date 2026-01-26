import { Banknote, CalendarClock, ChevronRight, FolderOpen, ListChecks, type LucideIcon, Target } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { fitText } from "@/lib/fit";
import { daysLeft, formatDate, formatMoney, leftText } from "@/lib/format";
import { describeChecks, describeFiles } from "@/lib/overview";
import type { TenderDetail } from "@/lib/types";

/** What a person needs first to decide about a tender. The cards below hold the details. */
export function DecisionStrip({ tender, base }: { tender: TenderDetail; base: string }) {
  const t = useT();
  const deadline = tender.deadline_at || tender.deadline;
  const days = daysLeft(deadline);
  const files = describeFiles(t, tender);
  const checks = describeChecks(t, tender.progress);
  const fit = fitText(t, tender.fit);
  return (
    <ul className="panel decision" aria-label={t("At a glance")}>
      <Fact
        icon={CalendarClock}
        label={t("Deadline")}
        main={formatDate(t, deadline)}
        more={leftText(t, days)}
        state={days === null ? "none" : days < 0 ? "none" : days <= 7 ? "bad" : "good"}
      />
      <Fact
        icon={Banknote}
        label={t("Estimated value")}
        main={formatMoney(t, tender.estimated_value, tender.currency)}
        more={t("From the official notice")}
      />
      {fit && (
        <Fact
          icon={Target}
          label={t("Fit with your company")}
          main={fit}
          more={t("An automatic guess, not proof")}
          state={tender.fit?.decision === "shortlist" ? "good" : "wait"}
        />
      )}
      <Fact
        icon={FolderOpen}
        label={t("Documents")}
        main={files.main}
        more={files.more}
        state={files.good ? "good" : "wait"}
        href={`${base}/files`}
      />
      <Fact
        icon={ListChecks}
        label={t("Checked by a person")}
        main={checks.main}
        more={checks.more}
        state={checks.good ? "good" : tender.progress.total ? "wait" : "none"}
        href={`${base}/requirements`}
      />
    </ul>
  );
}

interface FactProps {
  icon: LucideIcon;
  label: string;
  main: string;
  more: string;
  state?: "good" | "wait" | "bad" | "none";
  href?: string;
}

function Fact({ icon: Icon, label, main, more, state = "none", href }: FactProps) {
  const text = (
    <>
      <Icon aria-hidden="true" />
      <span className="decision-label">{label}</span>
      <strong>{main}</strong>
      <span className="decision-more">
        {more}
        {href && <ChevronRight aria-hidden="true" />}
      </span>
    </>
  );
  return <li data-state={state}>{href ? <Link href={href}>{text}</Link> : <div>{text}</div>}</li>;
}
