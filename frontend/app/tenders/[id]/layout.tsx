import { BackLink } from "@/components/layout/back-link";
import { Dock, TenderBar } from "@/components/tenders/tender-nav";
import { daysLeft } from "@/lib/format";
import { loadTender } from "@/lib/tender";
import { splitTitle } from "@/lib/titles";

/** What all screens of one tender share: the bar on top and the menu below. */
export default async function TenderLayout({ children, params }: LayoutProps<"/tenders/[id]">) {
  const result = await loadTender(params);
  if ("error" in result) {
    // The page itself says what went wrong, so every screen shows it in the same place.
    return (
      <div className="tender">
        <div className="tender-bar">
          <BackLink />
        </div>
        {children}
      </div>
    );
  }
  const tender = result.data;
  return (
    <div className="tender">
      <TenderBar
        id={tender.tender_id}
        name={splitTitle(tender.title, tender.buyer).name}
        days={daysLeft(tender.deadline_at || tender.deadline)}
        conflicts={tender.progress.conflicts}
        fits={tender.bid && tender.bid.status}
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
