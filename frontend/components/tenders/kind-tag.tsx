import { Handshake, HardHat, type LucideIcon, Package } from "lucide-react";

import { useT } from "#i18n";
import { KINDS } from "@/lib/ranges";
import type { Kind } from "@/lib/types";

const ICONS: Record<Kind, LucideIcon> = { works: HardHat, services: Handshake, supplies: Package };

/** Works, services or supplies. The color is the same everywhere, also in the chart. */
export function KindTag({ kind }: { kind?: Kind | null }) {
  const t = useT();
  if (!kind) return null;
  const Icon = ICONS[kind];
  return (
    <span className="kind" data-kind={kind}>
      <Icon aria-hidden="true" />
      {t(KINDS[kind])}
    </span>
  );
}
