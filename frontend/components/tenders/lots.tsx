import { Layers, TriangleAlert } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { Card } from "@/components/ui/card";
import { pageLink } from "@/lib/checks";
import { formatDate, formatMoney } from "@/lib/format";
import type { Cited, TenderDetail } from "@/lib/types";

const FIRST = 10;

function Values({ items, base, show }: { items: Cited[]; base: string; show: (value: string) => string }) {
  const t = useT();
  return (
    <ul>
      {items.map((item, index) => (
        <li key={index}>
          <span className="muted">{t(item.name)}</span> <strong>{show(item.value)}</strong>{" "}
          <Link href={pageLink(base, item)} title={item.excerpt}>
            {item.document} {t("p. {0}", item.page)}
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** The lots of a tender, first as the official notice gives them and then as the documents do. */
export function Lots({ tender, base, all = false }: { tender: TenderDetail; base: string; all?: boolean }) {
  const t = useT();
  const { lots, notice_lots: official } = tender;
  if (!lots.length && !official.length) return null;
  const money = (value: string) => formatMoney(t, Number(value), "EUR", 2);
  const rest = (count: number) => !all && count > FIRST && <p className="hint">{t("{0} more", count - FIRST)}</p>;
  const end = all ? undefined : FIRST;
  return (
    <Card title={t("Lots")} icon={Layers} className="lots">
      {official.length > 0 && (
        <>
          <h3 className="eyebrow">
            {t("In the official notice")} <span>{official.length}</span>
          </h3>
          <ol>
            {official.slice(0, end).map((lot, index) => (
              <li key={index}>
                <span lang="it">{lot.title}</span>
                <span className="lot-values">
                  {lot.value && <strong>{money(lot.value)}</strong>}
                  {lot.deadline && <span>{t("until {0}", formatDate(t, lot.deadline))}</span>}
                  {lot.cig && <span className="code">{t("CIG {0}", lot.cig)}</span>}
                </span>
              </li>
            ))}
          </ol>
          {rest(official.length)}
          <p className="hint">
            {t("In the order of the notice, which can differ from the lot numbers.")}{" "}
            {tender.notice_url && <a href={tender.notice_url}>{t("Open the official notice")}</a>}
          </p>
        </>
      )}
      {lots.length > 0 && (
        <>
          <h3 className="eyebrow">
            {t("In the documents")} <span>{lots.length}</span>
          </h3>
          <ol>
            {lots.slice(0, end).map((lot) => (
              <li key={lot.lot}>
                <span>
                  {t("Lot {0}", lot.lot)} {lot.cig && <span className="code">{t("CIG {0}", lot.cig)}</span>}
                </span>
                <Values items={lot.amounts} base={base} show={money} />
                <Values items={lot.deadlines} base={base} show={(value) => formatDate(t, value)} />
                {lot.unclear && (
                  <p className="lot-warning">
                    <TriangleAlert aria-hidden="true" />
                    {t("The documents give different values. Check which one is right.")}
                  </p>
                )}
              </li>
            ))}
          </ol>
          {rest(lots.length)}
          <p className="hint">{t("Found automatically, so some may be missing. Read the page, then decide.")}</p>
        </>
      )}
    </Card>
  );
}
