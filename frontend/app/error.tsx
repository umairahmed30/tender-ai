"use client";

import { useRouter } from "next/navigation";
import { startTransition } from "react";

import { useT } from "#i18n";
import { LoadProblem } from "@/components/ui/load-problem";

/** The last safety net: something in a page failed unexpectedly. */
export default function PageError({ reset }: { error: Error; reset: () => void }) {
  const t = useT();
  const router = useRouter();
  return (
    <LoadProblem
      title={t("Something went wrong on this page")}
      message={t("Your saved data is not affected. Try again, or go back to the list.")}
      back={{ href: "/tenders", name: t("Back to tenders") }}
      retry={() =>
        startTransition(() => {
          router.refresh();
          reset();
        })
      }
    />
  );
}
