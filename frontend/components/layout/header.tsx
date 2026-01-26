import { Database, RefreshCw, ShieldCheck, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { useT } from "#i18n";
import { LangSwitch } from "@/components/layout/lang-switch";
import { Nav } from "@/components/layout/nav";
import { PersonMenu } from "@/components/layout/person-menu";
import { ThemeSwitch } from "@/components/layout/theme-switch";
import { attempt, getHealth, getUnread, getUpdates } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { freshness } from "@/lib/freshness";
import { getT } from "@/lib/i18n/server";
import type { Theme } from "@/lib/theme";

/** The top bar. The menu shows at once, and its numbers follow when the server has counted them. */
export function Header({ theme }: { theme: Theme }) {
  const t = useT();
  return (
    <>
      <header className="topbar">
        <Link href="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            <ShieldCheck />
          </span>
          <span className="brand-name">{t("Tender AI")}</span>
        </Link>
        <Suspense fallback={<Nav />}>
          <NavWithNews />
        </Suspense>
        <Suspense>
          <Saved />
        </Suspense>
        <LangSwitch />
        <ThemeSwitch start={theme} />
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
  if ("error" in unread) return <Nav />;
  const { companies, bids, reminders, late_tasks: late, running } = unread.data;
  return <Nav unread={{ "/updates": companies, "/bids": bids + reminders + late }} running={running} />;
}

/** How current the data is. Leads to the update. */
async function Saved() {
  const t = await getT();
  const [health, updates] = await Promise.all([attempt(getHealth()), attempt(getUpdates(7))]);
  if ("error" in health || "error" in updates) return null;
  const { state, text } = freshness(t, updates.data);
  const Icon = state === "running" ? RefreshCw : state === "fresh" ? Database : TriangleAlert;
  return (
    <Link href="/updates" className="saved" data-state={state}>
      <Icon aria-hidden="true" data-spin={state === "running"} />
      <span>
        {text}
        {state === "old" && <span className="sr-only">{t(", may be out of date")}</span>}
      </span>
      <span className="saved-count">{t("{0} tenders", formatCount(t, health.data.tenders))}</span>
    </Link>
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
