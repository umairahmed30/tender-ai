import { Crosshair, ScanText } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { Card } from "@/components/ui/card";
import { Point } from "@/components/ui/point";
import type { Line, Summary } from "@/lib/summary";

const FIRST = 5;

function Lines({ lines, base, all }: { lines: Line[]; base: string; all: boolean }) {
  const t = useT();
  return (
    <>
      <ul>
        {lines.slice(0, all ? undefined : FIRST).map(({ text, note, status, clause }) => (
          <Point key={text} status={status}>
            {text}
            {note && <strong className="point-note">{note}</strong>}
            {clause && (
              <Link href={`${base}/requirements?r=${clause.key}`} className="cite">
                <Crosshair aria-hidden="true" />
                <span>{clause.source}</span> {t("p. {0}", clause.page)}
              </Link>
            )}
          </Point>
        ))}
      </ul>
      {!all && lines.length > FIRST && <Link href={`${base}/requirements`}>{t("{0} more", lines.length - FIRST)}</Link>}
    </>
  );
}

interface Props {
  summary: Summary;
  base: string;
  company: string | null;
  /** On paper nothing can be opened, so every line is there. */
  all?: boolean;
}

/** The tender on half a page: what it is, what it asks, what could go wrong, and how it fits. */
export function InShort({ summary, base, company, all = false }: Props) {
  const t = useT();
  const { sentence, needs, risks, company: fit } = summary;
  return (
    <Card title={t("In short")} icon={ScanText} className="in-short">
      <p className="in-short-lead">{sentence}</p>
      <h3>{t("What it asks")}</h3>
      {needs.length ? (
        <Lines lines={needs} base={base} all={all} />
      ) : (
        <p className="hint">{t("No clear requirement was found. There may still be some, so read the files.")}</p>
      )}
      <h3>{t("What to watch")}</h3>
      {risks.length ? (
        <Lines lines={risks} base={base} all={all} />
      ) : (
        <p className="hint">{t("Nothing stands out in the saved data. That does not mean there is no risk.")}</p>
      )}
      {company && fit.length > 0 && (
        <>
          <h3>{t("For {0}", company)}</h3>
          <ul>
            {fit.map(({ status, text }) => (
              <Point key={text} status={status}>
                {text}
              </Point>
            ))}
          </ul>
        </>
      )}
      <p className="hint in-short-note">
        {t(
          "Put together automatically from the saved facts, so some may be missing. Read the documents before you decide.",
        )}
      </p>
    </Card>
  );
}
