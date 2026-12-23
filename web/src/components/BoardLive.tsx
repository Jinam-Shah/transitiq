"use client";

import { useEffect, useState } from "react";
import { Radio } from "lucide-react";
import { minutesUntil } from "@/lib/format";
import type { Prediction } from "@/lib/types";

/** Live departures of this route, this way, from the stop where you board. */
export function BoardLive({ stop, route, direction }: { stop: string; route: string; direction: number }) {
  const [rows, setRows] = useState<Prediction[] | null>(null);
  useEffect(() => {
    let live = true;
    const load = () =>
      fetch(`/api/live?kind=predictions&stop=${encodeURIComponent(stop)}&route=${encodeURIComponent(route)}`)
        .then((r) => (r.ok ? r.json() : { data: [] }))
        .then((b) => live && setRows((b.data ?? []).filter((p: Prediction) => p.direction_id === direction)))
        .catch(() => live && setRows([]));
    load();
    const t = setInterval(load, 20_000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [stop, route, direction]);
  if (!rows?.length) return null;
  return (
    <p className="mt-1 flex items-center gap-1.5 text-emerald-700">
      <Radio size={14} /> Live: {rows.slice(0, 3).map((p) => p.status ?? minutesUntil(p.time ?? p.arrival_time ?? p.departure_time)).join(", ")}
    </p>
  );
}
