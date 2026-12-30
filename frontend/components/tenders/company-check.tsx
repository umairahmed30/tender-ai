import { ClipboardCheck, Crosshair } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { Card } from "@/components/ui/card";
import { Point } from "@/components/ui/point";
import { ROLES } from "@/lib/company";
import { formatDate, formatMoney } from "@/lib/format";
import type { T } from "@/lib/i18n/translate";
import { checkText } from "@/lib/summary";
import type { CompanyRecord, RequirementCheck, TenderDetail } from "@/lib/types";

const VERDICTS: Record<RequirementCheck["status"], string> = {
  pass: "Meets the stated requirement according to your company data. Verify before bidding.",
  fail: "Does not meet it according to your company data. Verify before you decide.",
  review: "A person must check this.",
  unknown: "Not enough company data.",
};
const FIRST_RECORDS = 4;

/** One company record in a line: name, amount, dates, details and file. */
export function describeRecord(t: T, record: CompanyRecord): string {
  const day = (text: string) => (text.length > 4 ? formatDate(t, text) : text);
  const dates =
    record.type === "certificate"
      ? record.until && t("valid until {0}", formatDate(t, record.until))
      : [record.from, record.until].flatMap((text) => (text ? [day(text)] : [])).join(" – ");
  return [
    record.name,
    record.amount && formatMoney(t, Number(record.amount), "EUR"),
    dates,
    ...record.details,
    record.role && t(ROLES[record.role] ?? record.role),
    record.file && t("file {0}", record.file),
  ]
    .filter(Boolean)
    .join(", ");
}

/** Each rule of the buyer beside the company records it was compared with. */
export function CompanyCheck({ tender, company, base }: { tender: TenderDetail; company: string; base: string }) {
  const t = useT();
  if (!tender.checks.length) return null;
  return (
    <Card title={t("{0} against each requirement", company)} icon={ClipboardCheck} className="company-check">
      <p className="check-warning">{t(tender.checks_notice)}</p>
      <ul>
        {tender.checks.map((check, index) => (
          <Point key={`${check.key}-${index}`} status={check.status}>
            <h3>
              {t(check.title)}: {t(check.asks)}
            </h3>
            <p>
              <strong>{checkText(t, check)}.</strong> {t(VERDICTS[check.status])}
            </p>
            <p className="rule-source">
              <span>{t("In the documents")}</span>{" "}
              <q lang="it">{check.excerpt.length > 220 ? `${check.excerpt.slice(0, 220)}…` : check.excerpt}</q>{" "}
              <Link href={`${base}/requirements?r=${check.key}`} className="cite">
                <Crosshair aria-hidden="true" />
                <span>{check.document}</span> {t("p. {0}", check.page)}
              </Link>
            </p>
            {check.records.length > 0 && (
              <p className="rule-source">
                <span>{t("In your company data")}</span>{" "}
                {check.records
                  .slice(0, FIRST_RECORDS)
                  .map((record) => describeRecord(t, record))
                  .join("; ")}
                {check.records.length > FIRST_RECORDS && ` ${t("and {0} more", check.records.length - FIRST_RECORDS)}`}
              </p>
            )}
          </Point>
        ))}
      </ul>
      <p className="hint">
        <Link href="/company">{t("Change your company data")}</Link>
      </p>
    </Card>
  );
}
