import { forward } from "@/lib/api";

export async function POST(request: Request) {
  return forward("/updates/stop", request);
}
