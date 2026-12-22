"use client";

import { useEffect, useState } from "react";
import type { Prediction } from "@/lib/types";
import { minutesUntil } from "@/lib/format";

/** Next arrivals at a station, refreshed every 20 s (the API caches the same 20 s). */
export function LivePredictions({ stop }: { stop: string }) {
  const [rows, setRows] = useState<Prediction[] | null>(null);
  const [error, setError] = useState<string | null>(null);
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
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [stop]);
  if (error) return <p className="text-sm text-amber-800">Live predictions unavailable.</p>;
  if (rows === null) return <p className="text-sm text-slate-500">Loading live predictions…</p>;
  if (rows.length === 0) return <p className="text-sm text-slate-500">No upcoming trains predicted.</p>;
  return (
    <ul className="divide-y divide-slate-100 text-sm">
      {rows.slice(0, 8).map((p, i) => (
        <li key={i} className="flex justify-between py-1.5">
          <span>
            {p.route_id} · {p.headsign ?? `direction ${p.direction_id}`}
          </span>
          <span className="font-medium">{p.status ?? minutesUntil(p.arrival_time ?? p.departure_time)}</span>
        </li>
      ))}
    </ul>
  );
}
