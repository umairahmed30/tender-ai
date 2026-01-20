import { forward } from "@/lib/api";

/** The text of one page, and where a quotation stands on it. */
export async function GET(request: Request, { params }: RouteContext<"/api/pages/[id]/[name]/[page]/view">) {
  const { id, name, page } = await params;
  const query = new URL(request.url).search;
  return forward(
    `/tenders/${encodeURIComponent(id)}/documents/${encodeURIComponent(name)}/pages/${encodeURIComponent(page)}/view${query}`,
    request,
  );
}
