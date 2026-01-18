import { forward } from "@/lib/api";

export async function DELETE(request: Request, { params }: RouteContext<"/api/tenders/[id]/documents/[name]">) {
  const { id, name } = await params;
  return forward(`/tenders/${encodeURIComponent(id)}/documents/${encodeURIComponent(name)}`, request);
}
