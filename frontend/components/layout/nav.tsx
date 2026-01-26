"use client";

import { Building2, CalendarDays, ChartNoAxesColumn, FileUp, Gavel, List, Sparkles } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

import { useT } from "#i18n";
import { LinkPending } from "@/components/ui/link-pending";

const PAGES = [
  { href: "/", label: "Today", icon: CalendarDays, owns: (path: string) => path === "/" },
  { href: "/tenders", label: "Tenders", icon: List, owns: (path: string) => path.startsWith("/tenders") },
  { href: "/updates", label: "What's new", icon: Sparkles, owns: (path: string) => path.startsWith("/updates") },
  { href: "/documents", label: "Files to add", icon: FileUp, owns: (path: string) => path.startsWith("/documents") },
  { href: "/bids", label: "My bids", icon: Gavel, owns: (path: string) => path.startsWith("/bids") },
  { href: "/market", label: "Market", icon: ChartNoAxesColumn, owns: (path: string) => path.startsWith("/market") },
  { href: "/company", label: "My company", icon: Building2, owns: (path: string) => path.startsWith("/company") },
];

/** The main menu, with the number of new things beside each page. */
export function Nav({ unread = {}, running = false }: { unread?: Record<string, number>; running?: boolean }) {
  const t = useT();
  const path = usePathname();
  const nav = useRef<HTMLElement>(null);
  // On a phone the menu is wider than the screen. Keep the open page in view.
  useEffect(() => {
    const link = nav.current?.querySelector<HTMLElement>("[aria-current]");
    if (link) nav.current!.scrollLeft = link.offsetLeft - (nav.current!.clientWidth - link.offsetWidth) / 2;
  }, [path]);
  return (
    <nav ref={nav} className="nav" aria-label={t("Main")}>
      {PAGES.map(({ href, label, icon: Icon, owns }) => (
        <Link key={href} href={href} aria-current={owns(path) ? "page" : undefined}>
          <LinkPending />
          <Icon aria-hidden="true" />
          {t(label)}
          {running && href === "/updates" && (
            <span className="live">
              <span className="sr-only">{t(", an update is running")}</span>
            </span>
          )}
          {(unread[href] ?? 0) > 0 && (
            <span className="nav-count">
              {unread[href]} <span className="sr-only">{t("new")}</span>
            </span>
          )}
        </Link>
      ))}
    </nav>
  );
}
