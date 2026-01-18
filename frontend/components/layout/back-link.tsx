"use client";

import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { lastList } from "@/lib/visits";

/** Return to the list this tender was opened from, or to all tenders. */
export function BackLink() {
  const [{ href, name }] = useState(lastList);
  return (
    <Link href={href} className="back-link">
      <ChevronLeft aria-hidden="true" />
      {name}
    </Link>
  );
}
