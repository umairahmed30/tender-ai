"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** Reload the page's data every few seconds while something is still running. */
export function usePolling(active: boolean, seconds: number) {
  const router = useRouter();
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => router.refresh(), seconds * 1000);
    return () => clearInterval(timer);
  }, [active, seconds, router]);
}
