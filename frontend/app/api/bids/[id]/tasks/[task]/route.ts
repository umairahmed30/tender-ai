import { forward } from "@/lib/api";

async function send(request: Request, { params }: RouteContext<"/api/bids/[id]/tasks/[task]">) {
  const { id, task } = await params;
  return forward(`/bids/${encodeURIComponent(id)}/tasks/${encodeURIComponent(task)}`, request);
}

export { send as DELETE, send as PUT };
