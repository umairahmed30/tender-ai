import { useT } from "#i18n";

/** The frame around tender rows, with column headings on wide screens. */
export function Ledger({ children }: { children: React.ReactNode }) {
  const t = useT();
  return (
    <div className="panel ledger">
      <div className="ledger-head" aria-hidden="true">
        <span>{t("Deadline")}</span>
        <span>{t("Tender")}</span>
        <span>{t("Value")}</span>
      </div>
      {children}
    </div>
  );
}
