"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { rememberPage } from "@/lib/visits";

/** Notes the list a person is on. Shows nothing. */
export function RememberPage() {
  const path = usePathname();
  const search = useSearchParams().toString();
  useEffect(() => rememberPage(path, search), [path, search]);
  return null;
}
