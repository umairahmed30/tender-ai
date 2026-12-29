import { forward } from "@/lib/api";

export async function POST(request: Request, { params }: RouteContext<"/api/companies/[id]/seen">) {
  return forward(`/companies/${encodeURIComponent((await params).id)}/seen`, request);
}
