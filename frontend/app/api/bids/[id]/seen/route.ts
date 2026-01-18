import { forward } from "@/lib/api";

export async function POST(request: Request, { params }: RouteContext<"/api/bids/[id]/seen">) {
  return forward(`/bids/${encodeURIComponent((await params).id)}/seen`, request);
}
