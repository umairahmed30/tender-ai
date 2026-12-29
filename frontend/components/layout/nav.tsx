"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [
  { href: "/", label: "Tenders", owns: (path: string) => path === "/" || path.startsWith("/tenders") },
  { href: "/updates", label: "What's new", owns: (path: string) => path.startsWith("/updates") },
  { href: "/documents", label: "Files to add", owns: (path: string) => path.startsWith("/documents") },
  { href: "/bids", label: "My bids", owns: (path: string) => path.startsWith("/bids") },
  { href: "/company", label: "My company", owns: (path: string) => path.startsWith("/company") },
];

export function Nav({ unread = {} }: { unread?: Record<string, number> }) {
  const path = usePathname();
  return (
    <nav className="nav" aria-label="Main">
      {PAGES.map(({ href, label, owns }) => (
        <Link key={href} href={href} aria-current={owns(path) ? "page" : undefined}>
          {label}
          {(unread[href] ?? 0) > 0 && (
            <span className="nav-count">
              {unread[href]} <span className="sr-only">new</span>
            </span>
          )}
        </Link>
      ))}
    </nav>
  );
}
