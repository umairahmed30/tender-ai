"use client";

import {
  CalendarClock,
  Files,
  LayoutDashboard,
  ListChecks,
  type LucideIcon,
  MessageCircleQuestion,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { BackLink } from "@/components/layout/back-link";

interface BarProps {
  id: string;
  name: string;
  days: number | null;
  fits: string | null;
}

/** On every screen of a tender: the way back, its name and the time left. */
export function TenderBar({ id, name, days, fits }: BarProps) {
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
        {fits && <span className={`tag bid-${fits.toLowerCase()}`}>{fits}</span>}
        <span className="chip" data-state={state}>
          <CalendarClock aria-hidden="true" />
          {days === null
            ? "No deadline recorded"
            : days < 0
              ? "Closed"
              : days === 0
                ? "Closes today"
                : days === 1
                  ? "1 day left"
                  : `${days} days left`}
        </span>
      </div>
    </div>
  );
}

/** The screens of one tender, always within reach. */
export function Dock({ id, open, files }: { id: string; open: number; files: number }) {
  const path = usePathname();
  const base = `/tenders/${encodeURIComponent(id)}`;
  const items: { href: string; name: string; icon: LucideIcon; count?: number; about?: string }[] = [
    { href: base, name: "Overview", icon: LayoutDashboard },
    { href: `${base}/requirements`, name: "Requirements", icon: ListChecks, count: open, about: "to check" },
    { href: `${base}/files`, name: "Files", icon: Files, count: files, about: "documents saved" },
    { href: `${base}/questions`, name: "Ask", icon: MessageCircleQuestion },
  ];
  return (
    <nav className="dock" aria-label="Tender">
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
