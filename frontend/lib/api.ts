import "server-only";

import { connection } from "next/server";
import { cache } from "react";

import type {
  BidItem,
  Catalogue,
  Company,
  CompanyAlerts,
  Health,
  LabelQuestion,
  LabelSet,
  MissingList,
  TenderDetail,
  TenderList,
  Updates,
} from "./types";

const API_URL = (process.env.TENDER_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function fetchApi(path: string, init: RequestInit = {}): Promise<Response> {
  await connection();
  const headers = new Headers(init.headers);
  if (process.env.TENDER_API_KEY) headers.set("X-API-Key", process.env.TENDER_API_KEY);

  try {
    return await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError("The Python server is not answering. Start it with: python tender.py serve", 503);
  }
}

async function callApi(path: string, init: RequestInit = {}): Promise<unknown> {
  const response = await fetchApi(path, init);
  const body: unknown = await response.json().catch(() => null);
  if (response.ok) return body;

  const detail = (body as { detail?: unknown } | null)?.detail;
  if (response.status === 401) {
    throw new ApiError("The Python server needs a key. Set TENDER_API_KEY in frontend/.env.local.", 401);
  }
  const message = Array.isArray(detail)
    ? detail.map((item: { msg?: string }) => item.msg).join("; ")
    : typeof detail === "string"
      ? detail
      : `The Python server answered with error ${response.status}.`;
  throw new ApiError(message, response.status);
}

export const getHealth = cache(() => callApi("/health") as Promise<Health>);
export const getCatalogue = () => callApi("/catalogue") as Promise<Catalogue>;
export const getTenders = (query: URLSearchParams) => callApi(`/tenders?${query}`) as Promise<TenderList>;
export const getTender = (id: string) => callApi(`/tenders/${encodeURIComponent(id)}`) as Promise<TenderDetail>;

export const getMissing = (query: URLSearchParams) => callApi(`/missing?${query}`) as Promise<MissingList>;

export const getUnread = () => callApi("/unread") as Promise<{ companies: number; bids: number }>;
export const getBids = () => callApi("/bids") as Promise<BidItem[]>;
export const getCompanies = () => callApi("/companies") as Promise<Company[]>;
export const getAlerts = (days: number) => callApi(`/alerts?days=${days}`) as Promise<CompanyAlerts[]>;

export const getLabelSets = () => callApi("/labels") as Promise<LabelSet[]>;
export const getLabel = (set: string, tender: string, field: string) =>
  callApi(`/labels/${[set, tender, field].map(encodeURIComponent).join("/")}`) as Promise<LabelQuestion>;

export const getUpdates = (days: number) => callApi(`/updates?days=${days}`) as Promise<Updates>;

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
