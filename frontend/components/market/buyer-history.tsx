import { Trophy } from "lucide-react";
import Link from "next/link";

import { WinnerList } from "@/components/market/awards";
import { Card } from "@/components/ui/card";
import { attempt, getAwards } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { getT } from "@/lib/i18n/server";

/** On a tender: who won from this buyer before. Without saved results it stays away. */
export async function BuyerHistory({ buyer }: { buyer: string }) {
  const t = await getT();
  const result = await attempt(getAwards(new URLSearchParams({ buyer, months: "60" })));
  if ("error" in result || !result.data.numbers.awards) return null;
  const { numbers, winners } = result.data;
  return (
    <Card title={t("This buyer before")} icon={Trophy}>
      <p>
        <strong>{numbers.awards}</strong> {t("results")}
        {numbers.value > 0 && `, ${formatMoney(t, numbers.value, "EUR")} ${t("together")}`}
      </p>
      <WinnerList winners={winners.slice(0, 3)} />
      <p className="hint">{t("From the saved public notices only.")}</p>
      <Link href={`/market/awards?buyer=${encodeURIComponent(buyer)}`}>{t("See the results")}</Link>
    </Card>
  );
}
