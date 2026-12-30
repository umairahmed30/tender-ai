import { X } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { LinkPending } from "@/components/ui/link-pending";
import type { Chip } from "@/lib/filters";

/** The filters that are on. Each chip takes one of them away. */
export function FilterChips({ chips, clear }: { chips: Chip[]; clear: string }) {
  const t = useT();
  if (!chips.length) return null;
  return (
    <nav className="filter-chips" aria-label={t("Active filters")}>
      <ul>
        {chips.map(({ key, label, href }) => (
          <li key={key}>
            <Link href={href} scroll={false} aria-label={t("Remove filter: {0}", label)}>
              <LinkPending />
              <span>{label}</span>
              <X aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
      <Link href={clear} scroll={false} className="clear-all">
        {t("Clear all")}
      </Link>
    </nav>
  );
}
