import { forward } from "@/lib/api";

export async function POST(request: Request, { params }: RouteContext<"/api/tenders/[id]/questions">) {
  const { id } = await params;
  return forward(`/tenders/${encodeURIComponent(id)}/questions`, request);
}
