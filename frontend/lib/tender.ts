import "server-only";

import { notFound } from "next/navigation";
import { cache } from "react";

import { attempt, getTender } from "./api";

const load = cache((id: string) => attempt(getTender(id)));

/** Load the tender of a page address. The layout and the page share one request. */
export async function loadTender(params: Promise<{ id: string }>) {
  const { id } = await params;
  let name: string;
  try {
    name = decodeURIComponent(id);
  } catch {
    notFound();
  }
  const result = await load(name);
  if ("error" in result && result.error.status === 404) notFound();
  return result;
}
