import { forward } from "@/lib/api";

export async function PUT(request: Request, { params }: RouteContext<"/api/companies/[id]">) {
  return forward(`/companies/${encodeURIComponent((await params).id)}`, request);
}

export async function DELETE(request: Request, { params }: RouteContext<"/api/companies/[id]">) {
  return forward(`/companies/${encodeURIComponent((await params).id)}`, request);
}
