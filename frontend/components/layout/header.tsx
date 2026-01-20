import { Database, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { Nav } from "@/components/layout/nav";
import { PersonMenu } from "@/components/layout/person-menu";
import { attempt, getHealth, getUnread } from "@/lib/api";
import { formatCount } from "@/lib/format";

export function Header() {
  return (
    <>
      <header className="topbar">
        <Link href="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            <ShieldCheck />
          </span>
          Tender AI
        </Link>
        <Suspense fallback={<Nav />}>
          <NavWithNews />
        </Suspense>
        <Suspense>
          <Saved />
        </Suspense>
        <PersonMenu />
      </header>
      <Suspense>
        <Offline />
      </Suspense>
    </>
  );
}

async function NavWithNews() {
  const unread = await attempt(getUnread());
  return (
    <Nav unread={"error" in unread ? undefined : { "/updates": unread.data.companies, "/bids": unread.data.bids }} />
  );
}

async function Saved() {
  const health = await attempt(getHealth());
  if ("error" in health) return null;
  return (
    <p className="saved">
      <Database aria-hidden="true" />
      {formatCount(health.data.tenders)} tenders saved
    </p>
  );
}

/** Shown on every page, because nothing else works without the Python server. */
async function Offline() {
  const health = await attempt(getHealth());
  if (!("error" in health)) return null;
  return (
    <p className="offline" role="alert">
      {health.error.message}
    </p>
  );
}
