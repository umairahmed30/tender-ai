import { forward } from "@/lib/api";

export async function DELETE(request: Request, { params }: RouteContext<"/api/reminders/[id]">) {
  return forward(`/reminders/${encodeURIComponent((await params).id)}`, request);
}
