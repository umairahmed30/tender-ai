import "server-only";

import { notFound } from "next/navigation";
import { cache } from "react";

import { attempt, getCompanies, getTender } from "./api";

const load = cache(async (id: string) => {
  // The first saved company is also the one that the list compares with.
  const companies = await attempt(getCompanies());
  const company = "data" in companies ? companies.data[0]?.id : undefined;
  const result = await attempt(getTender(id, company));
  // A company that was deleted a moment ago must not hide the tender.
  return "error" in result && result.error.status === 422 ? attempt(getTender(id)) : result;
});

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
