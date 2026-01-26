import "server-only";

import { connection } from "next/server";
import { cache } from "react";

import { getT } from "./i18n/server";
import type {
  Award,
  AwardHistory,
  EarlyNotice,
  MarketOverview,
  BidCheck,
  BidItem,
  Catalogue,
  Company,
  CompanyAlerts,
  Health,
  LabelQuestion,
  LabelSet,
  MissingList,
  OpenTask,
  Progress,
  Reminder,
  SavedSearch,
  TenderDetail,
  TenderList,
  Today,
  Updates,
} from "./types";

const API_URL = (process.env.TENDER_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

/** An answer of the Python server that says what went wrong, with its status number. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Ask the Python server. Only this server does that, so the browser never sees its address or key. */
async function fetchApi(path: string, init: RequestInit = {}): Promise<Response> {
  await connection();
  const headers = new Headers(init.headers);
  if (process.env.TENDER_API_KEY) headers.set("X-API-Key", process.env.TENDER_API_KEY);

  try {
    return await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError(
      (await getT())("The Python server is not answering. Start it with: python tender.py serve"),
      503,
    );
  }
}

/** Ask for data, and turn an error into words for the reader. */
async function callApi(path: string, init: RequestInit = {}): Promise<unknown> {
  const response = await fetchApi(path, init);
  const body: unknown = await response.json().catch(() => null);
  if (response.ok) return body;

  const t = await getT();
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (response.status === 401) {
    throw new ApiError(t("The Python server needs a key. Set TENDER_API_KEY in frontend/.env.local."), 401);
  }
  const message = Array.isArray(detail)
    ? detail.map((item: { msg?: string }) => t((item.msg ?? "").replace(/^Value error, /, ""))).join("; ")
    : typeof detail === "string"
      ? t(detail)
      : t("The Python server answered with error {0}.", response.status);
  throw new ApiError(message, response.status);
}

// One function for each address of the API. `cache` means that a page asks only once, however many parts use it.

export const getHealth = cache(() => callApi("/health") as Promise<Health>);
export const getCatalogue = () => callApi("/catalogue") as Promise<Catalogue>;
export const getTenders = (query: URLSearchParams) => callApi(`/tenders?${query}`) as Promise<TenderList>;
export const getTender = (id: string, company?: number) =>
  callApi(`/tenders/${encodeURIComponent(id)}${company ? `?company=${company}` : ""}`) as Promise<TenderDetail>;

export const getBidCheck = (id: string, company?: number) =>
  callApi(`/tenders/${encodeURIComponent(id)}/bid-check${company ? `?company=${company}` : ""}`) as Promise<BidCheck>;

const market = (path: string, query: URLSearchParams) => callApi(`/market${path}?${query}`);
export const getMarket = (query: URLSearchParams) => market("", query) as Promise<MarketOverview>;
export const getAwards = (query: URLSearchParams) => market("/awards", query) as Promise<AwardHistory>;
export const getEnding = (query: URLSearchParams) => market("/ending", query) as Promise<Award[]>;
export const getEarly = (query: URLSearchParams) => market("/early", query) as Promise<EarlyNotice[]>;

export const getMissing = (query: URLSearchParams) => callApi(`/missing?${query}`) as Promise<MissingList>;

export const getUnread = cache(
  () =>
    callApi("/unread") as Promise<{
      companies: number;
      bids: number;
      reminders: number;
      late_tasks: number;
      running: boolean;
    }>,
);
export const getToday = () => callApi("/today") as Promise<Today>;
export const getBids = () => callApi("/bids") as Promise<BidItem[]>;
export const getCompanies = cache(() => callApi("/companies") as Promise<Company[]>);
export const getSearches = () => callApi("/searches") as Promise<SavedSearch[]>;
export const getTasks = () => callApi("/tasks") as Promise<OpenTask[]>;
export const getReminders = () => callApi("/reminders") as Promise<Reminder[]>;
/** Conflicts and checks of a list. One request for all rows, which each wait for it on their own. */
export const getMarks = cache(
  (ids: string) => callApi(`/marks?${new URLSearchParams({ ids })}`) as Promise<Record<string, Progress>>,
);
export const getAlerts = (days: number) => callApi(`/alerts?days=${days}`) as Promise<CompanyAlerts[]>;

export const getLabelSets = () => callApi("/labels") as Promise<LabelSet[]>;
export const getLabel = (set: string, tender: string, field: string) =>
  callApi(`/labels/${[set, tender, field].map(encodeURIComponent).join("/")}`) as Promise<LabelQuestion>;

/** Shared by the top bar and the page. */
export const getUpdates = cache((days: number) => callApi(`/updates?days=${days}`) as Promise<Updates>);

/** Wait for API data, turning a failure into a value the page can show. */
export async function attempt<T>(request: Promise<T>): Promise<{ data: T } | { error: ApiError }> {
  try {
    return { data: await request };
  } catch (error) {
    if (error instanceof ApiError) return { error };
    throw error;
  }
}

/** Pass a page picture on to the browser. */
export async function getPagePicture(id: string, name: string, page: string): Promise<Response> {
  const path = `/tenders/${encodeURIComponent(id)}/documents/${encodeURIComponent(name)}/pages/${encodeURIComponent(page)}`;
  const result = await attempt(fetchApi(path));
  if ("error" in result) return new Response(null, { status: result.error.status });
  if (!result.data.ok) return new Response(null, { status: result.data.status });
  return new Response(result.data.body, {
    headers: { "Content-Type": "image/png", "Cache-Control": "private, max-age=3600" },
  });
}

/** Pass a browser request on to the API, so the key never reaches the browser. */
export async function forward(path: string, request: Request): Promise<Response> {
  const init: RequestInit & { duplex?: "half" } = { method: request.method, signal: request.signal };
  const headers: Record<string, string> = {};
  const person = request.headers.get("x-person");
  if (person) headers["X-Person"] = person;
  init.headers = headers;
  if (request.body) {
    // Files are streamed through instead of being held in memory.
    init.body = request.body;
    init.duplex = "half";
    // The API refuses types that other websites could send without permission.
    headers["Content-Type"] = request.headers.get("content-type") ?? "";
  }
  const result = await attempt(callApi(path, init));
  if ("error" in result) return Response.json({ detail: result.error.message }, { status: result.error.status });
  return Response.json(result.data);
}
