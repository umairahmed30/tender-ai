import { forward } from "@/lib/api";

async function send(request: Request, { params }: RouteContext<"/api/tenders/[id]/hidden">) {
  return forward(`/tenders/${encodeURIComponent((await params).id)}/hidden`, request);
}

export { send as DELETE, send as PUT };
