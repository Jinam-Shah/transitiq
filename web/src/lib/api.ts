/**
 * Server-side client for the TransitIQ API (Phase 8). The API key stays on the server; the
 * browser never talks to the API directly (D-034). Next's fetch cache keeps repeated page
 * views from re-asking the API: reliability data changes once a day, live data every ~20 s.
 */
import "server-only";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | string[] | undefined>;

export function apiUrl(path: string, params: Params = {}) {
  const base = process.env.TRANSITIQ_API_URL ?? "http://localhost:8000";
  const url = new URL(path, base.endsWith("/") ? base : base + "/");
  for (const [k, v] of Object.entries(params)) {
    if (Array.isArray(v)) for (const item of v) url.searchParams.append(k, item);
    else if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
  }
  return url;
}

export async function api<T>(
  path: string,
  params: Params = {},
  revalidate = 300,
): Promise<T> {
  const headers: Record<string, string> = { accept: "application/json" };
  if (process.env.TRANSITIQ_API_KEY) headers["x-api-key"] = process.env.TRANSITIQ_API_KEY;
  const res = await fetch(apiUrl(path, params), { headers, next: { revalidate } });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return (await res.json()) as T;
}
