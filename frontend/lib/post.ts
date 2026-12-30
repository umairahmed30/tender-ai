import { TRANSLATORS } from "./i18n/translate";
import { personName } from "./person";

/** The language of the page, for code outside the components. */
const pageT = () => TRANSLATORS[document.documentElement.lang === "it" ? "it" : "en"];

/** Call our own server and explain any failure in plain words. */
export async function call<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  const headers = new Headers(init.headers);
  // Headers can only hold plain letters, so names are encoded.
  if (init.method !== "GET" && personName()) headers.set("X-Person", encodeURIComponent(personName()));
  try {
    response = await fetch(path, { ...init, headers });
  } catch {
    throw new Error(pageT()("Could not reach the page's server. Check that it is running."));
  }
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      (data as { detail?: string } | null)?.detail || pageT()("The request failed ({0}).", response.status),
    );
  }
  return data as T;
}

/** Send something as JSON. */
export function post<T>(path: string, body: unknown): Promise<T> {
  return call<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
