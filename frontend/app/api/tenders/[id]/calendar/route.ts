import { attempt, getTender } from "@/lib/api";
import { calendarFile } from "@/lib/calendar";
import { getT } from "@/lib/i18n/server";

/** The deadline of a tender as a file for Google Calendar, Outlook and others. */
export async function GET(_request: Request, { params }: RouteContext<"/api/tenders/[id]/calendar">) {
  const { id } = await params;
  const result = await attempt(getTender(id));
  if ("error" in result) return new Response(result.error.message, { status: result.error.status });
  const t = await getT();
  const file = calendarFile(t, result.data);
  if (!file) return new Response(t("This tender has no deadline."), { status: 404 });
  return new Response(file, {
    headers: {
      "Content-Type": "text/calendar; charset=utf-8",
      "Content-Disposition": `attachment; filename="deadline-${id.replace(/[^\w-]/g, "")}.ics"`,
      "Cache-Control": "no-store",
    },
  });
}
