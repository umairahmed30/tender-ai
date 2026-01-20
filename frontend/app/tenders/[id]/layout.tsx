import { BackLink } from "@/components/layout/back-link";
import { Problem } from "@/components/ui/problem";
import { Dock, TenderBar } from "@/components/tenders/tender-nav";
import { STATUS_NAMES } from "@/lib/bids";
import { daysLeft } from "@/lib/format";
import { loadTender } from "@/lib/tender";
import { splitTitle } from "@/lib/titles";

export default async function TenderLayout({ children, params }: LayoutProps<"/tenders/[id]">) {
  const result = await loadTender(params);
  if ("error" in result) {
    return (
      <>
        <div className="tender-bar">
          <BackLink />
        </div>
        <Problem title="This tender is not available">{result.error.message}</Problem>
      </>
    );
  }
  const tender = result.data;
  return (
    <div className="tender">
      <TenderBar
        id={tender.tender_id}
        name={splitTitle(tender.title, tender.buyer).name}
        days={daysLeft(tender.deadline_at || tender.deadline)}
        fits={tender.bid && STATUS_NAMES[tender.bid.status]}
      />
      {children}
      <Dock
        id={tender.tender_id}
        open={tender.progress.total - tender.progress.checked}
        files={tender.document_count}
      />
    </div>
  );
}
