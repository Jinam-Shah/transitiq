"use client";

import { useEffect, useState } from "react";
import { RouteChip } from "@/components/LineDots";
import { minutesUntil } from "@/lib/format";
import { LINE_COLOR, ROUTE_BY_ID } from "@/lib/network";
import type { Prediction } from "@/lib/types";

/** Next arrivals at a station, grouped by direction, refreshed every 20 s (the API caches 20 s). */
export function LivePredictions({ stop }: { stop: string }) {
  const [rows, setRows] = useState<Prediction[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [, tick] = useState(0);
  useEffect(() => {
    let live = true;
    async function load() {
      try {
        const res = await fetch(`/api/live?kind=predictions&stop=${encodeURIComponent(stop)}`);
        const body = await res.json();
        if (!res.ok) throw new Error(body.detail ?? res.statusText);
        if (live) {
          setRows(body.data);
          setError(null);
        }
      } catch (e) {
        if (live) setError(String(e));
      }
    }
    load();
    const t = setInterval(load, 20_000);
    const t2 = setInterval(() => tick((x) => x + 1), 10_000);
    return () => {
      live = false;
      clearInterval(t);
      clearInterval(t2);
    };
  }, [stop]);
  if (error) return <p className="text-sm text-amber-800">Live predictions unavailable.</p>;
  if (rows === null) return <p className="text-sm text-slate-500">Loading live predictions…</p>;
  const upcoming = rows.filter((p) => p.arrival_time || p.departure_time || p.status);
  if (upcoming.length === 0) return <p className="text-sm text-slate-500">No upcoming trains predicted.</p>;
  return (
    <ul className="divide-y divide-slate-100 text-sm">
      {upcoming.slice(0, 10).map((p, i) => {
        const info = p.route_id ? ROUTE_BY_ID[p.route_id] : undefined;
        return (
          <li key={i} className="flex items-center justify-between gap-3 py-2">
            <span className="flex items-center gap-2">
              <RouteChip label={info?.short ?? p.route_id ?? "?"} color={(p.route_id && LINE_COLOR[p.route_id]) || "#64748b"} />
              <span>{p.headsign ?? `direction ${p.direction_id}`}</span>
            </span>
            <span className="font-semibold tabular-nums">{p.status ?? minutesUntil(p.arrival_time ?? p.departure_time)}</span>
          </li>
        );
      })}
    </ul>
  );
}
