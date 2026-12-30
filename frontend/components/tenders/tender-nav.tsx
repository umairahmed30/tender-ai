"use client";

import {
  CalendarClock,
  ClipboardCheck,
  Files,
  LayoutDashboard,
  ListChecks,
  type LucideIcon,
  MessageCircleQuestion,
  TriangleAlert,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useT } from "#i18n";
import { BackLink } from "@/components/layout/back-link";
import { STATUS_NAMES } from "@/lib/bids";
import { leftText } from "@/lib/format";
import { describeConflicts } from "@/lib/overview";
import type { BidStatus } from "@/lib/types";

interface BarProps {
  id: string;
  name: string;
  days: number | null;
  fits: BidStatus | null;
  /** Open contradictions between the documents and the notice. */
  conflicts: number;
}

/** On every screen of a tender: the way back, its name and the time left. */
export function TenderBar({ id, name, days, fits, conflicts }: BarProps) {
  const t = useT();
  const overview = usePathname().endsWith(`/tenders/${encodeURIComponent(id)}`);
  const state = days === null ? "unknown" : days < 0 ? "closed" : days <= 7 ? "soon" : "open";
  return (
    <div className="tender-bar">
      <BackLink />
      {!overview && (
        <p className="tender-bar-name" title={name}>
          <strong lang="it">{name}</strong>
          <span className="code">{id}</span>
        </p>
      )}
      <div className="tender-bar-chips">
        {conflicts > 0 && !overview && (
          <Link href={`/tenders/${encodeURIComponent(id)}#conflicts`} className="chip" data-state="conflict">
            <TriangleAlert aria-hidden="true" />
            {describeConflicts(t, conflicts)}
          </Link>
        )}
        {fits && <span className={`tag bid-${fits}`}>{t(STATUS_NAMES[fits])}</span>}
        <span className="chip" data-state={state}>
          <CalendarClock aria-hidden="true" />
          {leftText(t, days)}
        </span>
      </div>
    </div>
  );
}

/** The screens of one tender, always within reach. */
export function Dock({ id, open, files }: { id: string; open: number; files: number }) {
  const t = useT();
  const path = usePathname();
  const base = `/tenders/${encodeURIComponent(id)}`;
  const items: { href: string; name: string; icon: LucideIcon; count?: number; about?: string }[] = [
    { href: base, name: t("Overview"), icon: LayoutDashboard },
    { href: `${base}/requirements`, name: t("Requirements"), icon: ListChecks, count: open, about: t("to check") },
    { href: `${base}/check`, name: t("Bid check"), icon: ClipboardCheck },
    { href: `${base}/files`, name: t("Files"), icon: Files, count: files, about: t("documents saved") },
    { href: `${base}/questions`, name: t("Ask"), icon: MessageCircleQuestion },
  ];
  return (
    <nav className="dock" aria-label={t("Tender")}>
      {items.map(({ href, name, icon: Icon, count, about }) => (
        <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>
          <Icon aria-hidden="true" />
          {name}
          {count ? (
            <span className="dock-count">
              {count}
              <span className="sr-only"> {about}</span>
            </span>
          ) : null}
        </Link>
      ))}
    </nav>
  );
}
