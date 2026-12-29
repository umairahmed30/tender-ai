/** The frame around tender rows, with column headings on wide screens. */
export function Ledger({ children }: { children: React.ReactNode }) {
  return (
    <div className="panel ledger">
      <div className="ledger-head" aria-hidden="true">
        <span>Deadline</span>
        <span>Tender</span>
        <span>Value</span>
      </div>
      {children}
    </div>
  );
}
