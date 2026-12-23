"use client";

import { useEffect, useState } from "react";
import { minutesUntil } from "@/lib/format";
import type { Prediction } from "@/lib/types";

type Dir = { heading: string; stops: { id: string; name: string }[] };

/** Stops in order for each direction; tap one for this route's next arrivals there. */
export function BusStops({ route, directions, color }: { route: string; directions: Dir[]; color: string }) {
  const [open, setOpen] = useState<string | null>(null);
  const [rows, setRows] = useState<Prediction[] | null>(null);
  useEffect(() => {
    if (!open) return;
    let live = true;
    const [, stop] = open.split("|");
    const load = () =>
      fetch(`/api/live?kind=predictions&stop=${encodeURIComponent(stop)}&route=${encodeURIComponent(route)}`)
        .then((r) => (r.ok ? r.json() : { data: [] }))
        .then((b) => live && setRows(b.data ?? []))
        .catch(() => live && setRows([]));
    setRows(null);
    load();
    const t = setInterval(load, 20_000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [open, route]);
  return (
    <div className={`grid gap-6 ${directions.length > 1 ? "md:grid-cols-2" : ""}`}>
      {directions.map((d, di) => (
        <div key={di}>
          <p className="eyebrow mb-2">{d.heading}</p>
          <ol className="relative">
            {d.stops.map((s, i) => {
              const key = `${di}|${s.id}`;
              const isOpen = open === key;
              return (
                <li key={key} className="relative pl-6">
                  {i < d.stops.length - 1 && <span className="absolute left-[5px] top-3 h-full w-1 rounded" style={{ background: color }} aria-hidden="true" />}
                  <span className="absolute left-0 top-2 h-3.5 w-3.5 rounded-full border-[3px] bg-white" style={{ borderColor: color }} aria-hidden="true" />
                  <button type="button" className={`w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-slate-50 ${isOpen ? "bg-slate-50 font-semibold" : ""}`} onClick={() => setOpen(isOpen ? null : key)} aria-expanded={isOpen}>
                    {s.name}
                  </button>
                  {isOpen && (
                    <div className="mb-2 ml-2 rounded-lg bg-white px-2 py-1.5 text-sm shadow-sm ring-1 ring-slate-200">
                      {rows === null ? (
                        <span className="text-slate-500">Loading…</span>
                      ) : rows.filter((r) => r.direction_id === di).length === 0 ? (
                        <span className="text-slate-500">No buses predicted here right now.</span>
                      ) : (
                        <span>
                          Next:{" "}
                          {rows
                            .filter((r) => r.direction_id === di)
                            .slice(0, 3)
                            .map((r) => r.status ?? minutesUntil(r.time ?? r.arrival_time ?? r.departure_time))
                            .join(", ")}
                        </span>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      ))}
    </div>
  );
}
