/**
 * Browser -> this server -> TransitIQ API live endpoints. Keeps the API key on the server and
 * allows only the two live reads the pages poll (D-034).
 */
import { NextResponse } from "next/server";
import { api, ApiError } from "@/lib/api";

const ALLOWED = {
  predictions: { path: "v1/live/predictions", params: ["stop", "route"], ttl: 20 },
  vehicles: { path: "v1/live/vehicles", params: ["route"], ttl: 10 },
} as const;

export async function GET(request: Request) {
  const url = new URL(request.url);
  const kind = url.searchParams.get("kind") as keyof typeof ALLOWED | null;
  const spec = kind ? ALLOWED[kind] : undefined;
  if (!spec) return NextResponse.json({ detail: "unknown kind" }, { status: 400 });
  const params: Record<string, string> = {};
  for (const p of spec.params) {
    const v = url.searchParams.get(p);
    if (v && /^[A-Za-z0-9._-]{1,64}$/.test(v)) params[p] = v;
  }
  try {
    return NextResponse.json(await api(spec.path, params, spec.ttl));
  } catch (e) {
    const status = e instanceof ApiError ? e.status : 502;
    return NextResponse.json({ detail: String(e) }, { status });
  }
}
