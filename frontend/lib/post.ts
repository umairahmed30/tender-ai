import { personName } from "./person";

/** Call our own server and explain any failure in plain words. */
export async function call<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  const headers = new Headers(init.headers);
  // Headers can only hold plain letters, so names are encoded.
  if (init.method !== "GET" && personName()) headers.set("X-Person", encodeURIComponent(personName()));
  try {
    response = await fetch(path, { ...init, headers });
  } catch {
    throw new Error("Could not reach the page's server. Check that it is running.");
  }
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error((data as { detail?: string } | null)?.detail || `The request failed (${response.status}).`);
  }
  return data as T;
}

export function post<T>(path: string, body: unknown): Promise<T> {
  return call<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
