import type { LucideIcon } from "lucide-react";
import Link from "next/link";

import { LinkPending } from "@/components/ui/link-pending";

interface Props {
  label: string;
  options: { href: string; name: string; on: boolean; icon?: LucideIcon }[];
}

/** A few views of the same data. Each is a link, so it can be saved and opened again. */
export function Segmented({ label, options }: Props) {
  return (
    <nav className="segmented" aria-label={label}>
      {options.map(({ href, name, on, icon: Icon }) => (
        <Link key={href} href={href} scroll={false} aria-current={on ? "true" : undefined}>
          <LinkPending />
          {Icon && <Icon aria-hidden="true" />}
          {name}
        </Link>
      ))}
    </nav>
  );
}
