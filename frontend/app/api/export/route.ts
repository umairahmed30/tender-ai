import { attempt, getCompanies, getTenders } from "@/lib/api";
import { apiQuery, readFilters } from "@/lib/filters";
import { romeNow } from "@/lib/format";
import { getT } from "@/lib/i18n/server";
import { listCsv, listFileName } from "@/lib/list-csv";
import type { TenderSummary } from "@/lib/types";

const PER_REQUEST = 100;

/** Every tender of a filtered list, not only the page on screen. Takes the same address as /tenders. */
export async function GET(request: Request) {
  const params = new URL(request.url).searchParams;
  const saved = await attempt(getCompanies());
  const companies = "data" in saved ? saved.data : [];
  const filters = readFilters((key) => params.get(key) ?? "", companies);
  const query = apiQuery(filters, filters.company ?? companies[0]?.id ?? null);
  query.set("limit", String(PER_REQUEST));
  const items: TenderSummary[] = [];
  for (let total = 1; items.length < total;) {
    query.set("offset", String(items.length));
    const result = await attempt(getTenders(query));
    if ("error" in result) return new Response(result.error.message, { status: result.error.status });
    if (!result.data.items.length) break;
    items.push(...result.data.items);
    total = result.data.total;
  }
  return new Response(listCsv(await getT(), items), {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition": `attachment; filename="${listFileName(romeNow())}"`,
      "Cache-Control": "no-store",
    },
  });
}
