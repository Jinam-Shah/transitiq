"use client";

import { useEffect, useState } from "react";
import { RouteChip } from "@/components/LineDots";
import { minutesUntil } from "@/lib/format";
import { arrivalBoard, chipLabel, type Arrival } from "@/lib/network";

function Row({ a }: { a: Arrival }) {
  return (
    <li className="flex items-center justify-between gap-3 py-1.5">
      <span className="flex min-w-0 items-center gap-2">
        <RouteChip label={chipLabel(a)} color={a.route_color ?? "#64748b"} text={a.route_text_color ?? "#fff"} title={a.route_name ?? undefined} />
        <span className="truncate">{a.headsign ?? a.direction_name ?? "—"}</span>
      </span>
      <span className="shrink-0 font-semibold tabular-nums">{a.status ?? minutesUntil(a.time ?? a.arrival_time ?? a.departure_time)}</span>
    </li>
  );
}

/** A departure board: each line with both directions side by side, then buses and the rest. */
export function LivePredictions({ stop, compact = false }: { stop: string; compact?: boolean }) {
  const [rows, setRows] = useState<Arrival[] | null>(null);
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
  if (error) return <p className="text-sm text-amber-800">Live arrivals unavailable.</p>;
  if (rows === null) return <p className="text-sm text-slate-500">Loading live arrivals…</p>;
  const board = arrivalBoard(rows, compact ? 3 : 4);
  if (!board.lines.length && !board.others.length) return <p className="text-sm text-slate-500">Nothing predicted right now.</p>;
  return (
    <div className="space-y-5 text-sm">
      {board.lines.map((line) => (
        <div key={line.line}>
          <p className="mb-1 flex items-center gap-2 font-semibold">
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: line.color }} />
            {line.name}
          </p>
          <div className={`grid gap-x-6 ${line.columns.length > 1 && !compact ? "sm:grid-cols-2" : ""}`}>
            {line.columns.map((col) => (
              <div key={col.heading}>
                <p className="eyebrow mt-1">{col.heading}</p>
                <ul className="divide-y divide-slate-100">
                  {col.rows.map((a, i) => <Row key={i} a={a} />)}
                </ul>
              </div>
            ))}
          </div>
        </div>
      ))}
      {board.others.map((group) => (
          <div key={group.kind}>
            <p className="mb-1 font-semibold">{group.title}</p>
            <ul className={`grid gap-x-6 divide-y divide-slate-100 ${compact ? "" : "sm:grid-cols-2 sm:divide-y-0"}`}>
              {group.rows.slice(0, compact ? 6 : 12).map((a, i) => <Row key={i} a={a} />)}
            </ul>
          </div>
        ))}
    </div>
  );
}
