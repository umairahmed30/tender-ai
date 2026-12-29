import { forward } from "@/lib/api";

export async function POST(request: Request) {
  return forward("/companies", request);
}
