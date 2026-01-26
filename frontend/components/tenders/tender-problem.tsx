import { useT } from "#i18n";
import { LoadProblem } from "@/components/ui/load-problem";

/** Every screen of a tender shows this when the tender cannot be loaded, never a blank page. */
export function TenderProblem({ message }: { message: string }) {
  const t = useT();
  return (
    <LoadProblem
      title={t("This tender is not available")}
      message={message}
      back={{ href: "/tenders", name: t("Back to tenders") }}
    />
  );
}
