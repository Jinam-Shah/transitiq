"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import type { NetworkRoute } from "@/lib/types";

// The MBTA's frequent ("key") bus routes, every 15 minutes or better most of the day.
export const KEY_BUS_ROUTES = ["1", "15", "22", "23", "28", "32", "39", "57", "66", "71", "73", "77", "111", "116", "117"];

function RouteRow({ r }: { r: NetworkRoute }) {
  return (
    <Link href={`/buses/${r.route_id}`} className="flex items-center gap-3 rounded-xl px-2 py-2 no-underline hover:bg-slate-50 hover:no-underline">
      <span className="inline-flex h-7 min-w-11 items-center justify-center rounded-md px-1.5 text-sm font-bold" style={{ background: r.color, color: r.text_color }}>
        {r.short_name ?? r.name}
      </span>
      <span className="min-w-0 truncate text-sm text-slate-700">{r.long_name ?? r.name}</span>
    </Link>
  );
}

/** Search by number or place, then Silver Line, frequent routes, and every route. */
export function BusRouteList({ routes }: { routes: NetworkRoute[] }) {
  const [q, setQ] = useState("");
  const query = q.trim().toLowerCase();
  const matches = useMemo(
    () =>
      query
        ? routes.filter((r) =>
            (r.short_name ?? "").toLowerCase() === query ||
            (r.short_name ?? "").toLowerCase().startsWith(query) ||
            `${r.long_name ?? ""} ${r.name}`.toLowerCase().includes(query),
          )
        : [],
    [routes, query],
  );
  const silver = routes.filter((r) => r.kind === "silver_line");
  const key = KEY_BUS_ROUTES.map((id) => routes.find((r) => r.route_id === id)).filter(Boolean) as NetworkRoute[];
  const all = routes.filter((r) => r.kind === "bus");
  return (
    <div className="space-y-6">
      <div className="card">
        <label className="label" htmlFor="bus-q">Find a route</label>
        <div className="relative">
          <Search size={18} className="pointer-events-none absolute left-3 top-1/2 mt-0.5 -translate-y-1/2 text-slate-400" />
          <input id="bus-q" className="field pl-9" placeholder="Route number or a place: 39, Harvard, Dudley…" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
        </div>
        {query && (
          <div className="mt-3 grid gap-1 sm:grid-cols-2">
            {matches.slice(0, 20).map((r) => <RouteRow key={r.route_id} r={r} />)}
            {!matches.length && <p className="text-sm text-slate-500">No route matches &ldquo;{q}&rdquo;.</p>}
          </div>
        )}
      </div>
      <section className="card">
        <h2 className="mb-2 font-semibold">Silver Line</h2>
        <div className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">{silver.map((r) => <RouteRow key={r.route_id} r={r} />)}</div>
      </section>
      <section className="card">
        <h2 className="font-semibold">Frequent buses</h2>
        <p className="mb-2 text-sm text-slate-500">Every 15 minutes or better most of the day.</p>
        <div className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">{key.map((r) => <RouteRow key={r.route_id} r={r} />)}</div>
      </section>
      <section className="card">
        <h2 className="mb-2 font-semibold">All routes</h2>
        <div className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">{all.map((r) => <RouteRow key={r.route_id} r={r} />)}</div>
      </section>
    </div>
  );
}
