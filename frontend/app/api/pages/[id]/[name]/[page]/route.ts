import { getPagePicture } from "@/lib/api";

/** Show one page of a saved PDF as a picture. */
export async function GET(_request: Request, { params }: RouteContext<"/api/pages/[id]/[name]/[page]">) {
  const { id, name, page } = await params;
  return getPagePicture(id, name, page);
}
