import Link from "next/link";

import { Problem } from "@/components/ui/problem";

export default function NotFound() {
  return (
    <Problem title="Page not found">
      This page or tender does not exist. <Link href="/">See all tenders</Link>
    </Problem>
  );
}
