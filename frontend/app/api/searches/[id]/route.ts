import { forward } from "@/lib/api";

export async function DELETE(request: Request, { params }: RouteContext<"/api/searches/[id]">) {
  return forward(`/searches/${encodeURIComponent((await params).id)}`, request);
}
