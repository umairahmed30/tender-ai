import Link from "next/link";

import { rich, useT } from "#i18n";
import { Problem } from "@/components/ui/problem";

/** Shown for an address or a tender that does not exist. */
export default function NotFound() {
  const t = useT();
  return (
    <Problem title={t("Page not found")}>
      {rich(t, "This page or tender does not exist. {0}", <Link href="/tenders">{t("See all tenders")}</Link>)}
    </Problem>
  );
}
