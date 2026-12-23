/**
 * Browser -> this server -> TransitIQ API. Keeps the API key on the server and allows only
 * the reads the pages poll: live arrivals, vehicles, line status, elevator alerts, and the
 * network (route list, track shapes, stations) for the map (D-034, D-035).
 */
import { NextResponse } from "next/server";
import { api, ApiError } from "@/lib/api";

type Spec = { path: string; params: string[]; ttl: number; multi?: string[] };
const ALLOWED: Record<string, Spec> = {
  predictions: { path: "v1/live/predictions", params: ["stop", "route"], ttl: 20 },
  vehicles: { path: "v1/live/vehicles", params: ["route"], ttl: 10 },
  status: { path: "v1/live/status", params: [], ttl: 60 },
  accessibility: { path: "v1/live/accessibility", params: [], multi: ["station"], ttl: 120 },
  routes: { path: "v1/network/routes", params: [], multi: ["kind"], ttl: 3600 },
  network: { path: "v1/network/routes/{route}", params: [], ttl: 3600 },
  suggest: { path: "v1/places/suggest", params: [], ttl: 3600 },
  nearby: { path: "v1/places/nearby", params: [], ttl: 0 },
};
const COORD = /^-?\d{1,3}\.\d{1,7}$/;
const QUERY = /^[\p{L}\p{N} @&'.,/()-]{1,80}$/u; // what people type for a place
const SAFE = /^[A-Za-z0-9._-]{1,64}$/;
const ROUTE_LIST = /^[A-Za-z0-9._-]{1,64}(,[A-Za-z0-9._-]{1,64}){0,11}$/; // vehicles: up to 12 routes

export async function GET(request: Request) {
  const url = new URL(request.url);
  const spec = ALLOWED[url.searchParams.get("kind") ?? ""];
  if (!spec) return NextResponse.json({ detail: "unknown kind" }, { status: 400 });
  const params: Record<string, string | string[]> = {};
  for (const p of spec.params) {
    const v = url.searchParams.get(p);
    if (v && (SAFE.test(v) || (spec.path === "v1/live/vehicles" && p === "route" && ROUTE_LIST.test(v)))) params[p] = v;
  }
  for (const p of spec.multi ?? []) {
    const vs = url.searchParams.getAll(p).filter((v) => SAFE.test(v)).slice(0, 20);
    if (vs.length) params[p] = vs;
  }
  if (spec.path === "v1/places/nearby") {
    // rounded to ~10 m; used for this answer only, never stored (D-038)
    const lat = url.searchParams.get("lat") ?? "";
    const lon = url.searchParams.get("lon") ?? "";
    if (!COORD.test(lat) || !COORD.test(lon)) return NextResponse.json({ data: [] });
    params.lat = Number(lat).toFixed(4);
    params.lon = Number(lon).toFixed(4);
  }
  if (spec.path === "v1/places/suggest") {
    const q = url.searchParams.get("q") ?? "";
    if (!QUERY.test(q)) return NextResponse.json({ data: [] });
    params.q = q;
  }
  let path = spec.path;
  if (path.includes("{route}")) {
    const route = url.searchParams.get("route");
    if (!route || !SAFE.test(route)) return NextResponse.json({ detail: "route required" }, { status: 400 });
    path = path.replace("{route}", encodeURIComponent(route));
  }
  try {
    return NextResponse.json(await api(path, params, spec.ttl));
  } catch (e) {
    const status = e instanceof ApiError ? e.status : 502;
    return NextResponse.json({ detail: String(e) }, { status });
  }
}
