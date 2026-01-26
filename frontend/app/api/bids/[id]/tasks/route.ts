import { forward } from "@/lib/api";

export async function POST(request: Request, { params }: RouteContext<"/api/bids/[id]/tasks">) {
  return forward(`/bids/${encodeURIComponent((await params).id)}/tasks`, request);
}
