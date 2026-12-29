import { forward } from "@/lib/api";

export async function PUT(request: Request, { params }: RouteContext<"/api/bids/[id]">) {
  return forward(`/bids/${encodeURIComponent((await params).id)}`, request);
}

export async function DELETE(request: Request, { params }: RouteContext<"/api/bids/[id]">) {
  return forward(`/bids/${encodeURIComponent((await params).id)}`, request);
}
