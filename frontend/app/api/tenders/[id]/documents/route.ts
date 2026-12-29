import { forward } from "@/lib/api";

export async function POST(request: Request, { params }: RouteContext<"/api/tenders/[id]/documents">) {
  const { id } = await params;
  const name = new URL(request.url).searchParams.get("name") ?? "";
  return forward(`/tenders/${encodeURIComponent(id)}/documents?name=${encodeURIComponent(name)}`, request);
}
