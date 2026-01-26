"use client";

import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useT } from "#i18n";
import { lastList } from "@/lib/visits";

/** Return to the list this tender was opened from, or to all tenders. */
export function BackLink() {
  const t = useT();
  const [{ href, name }] = useState(lastList);
  return (
    <Link href={href} className="back-link">
      <ChevronLeft aria-hidden="true" />
      {t(name)}
    </Link>
  );
}
