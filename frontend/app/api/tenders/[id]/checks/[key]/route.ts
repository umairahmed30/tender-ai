import { forward } from "@/lib/api";

type Context = RouteContext<"/api/tenders/[id]/checks/[key]">;

async function address(params: Context["params"]) {
  const { id, key } = await params;
  return `/tenders/${encodeURIComponent(id)}/checks/${encodeURIComponent(key)}`;
}

export async function PUT(request: Request, { params }: Context) {
  return forward(await address(params), request);
}

export async function DELETE(request: Request, { params }: Context) {
  return forward(await address(params), request);
}
