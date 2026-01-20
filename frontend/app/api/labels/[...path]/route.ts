import { forward } from "@/lib/api";

async function send(request: Request, { params }: RouteContext<"/api/labels/[...path]">) {
  const { path } = await params;
  return forward(`/labels/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`, request);
}

export { send as GET, send as PUT };
