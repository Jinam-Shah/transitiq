"use client";

import { useMemo, useState } from "react";
import type { PlannerStation } from "@/lib/types";
import { LINES } from "@/lib/format";

/** Line, then origin and destination on that line. Submits `origin` and `destination`. */
export function StationPicker({ stations, origin, destination }: {
  stations: PlannerStation[];
  origin?: string;
  destination?: string;
}) {
  const initialLine = stations.find((s) => s.station_id === origin)?.line ?? "Red";
  const [line, setLine] = useState(initialLine);
  const onLine = useMemo(
    () =>
      stations
        .filter((s) => s.line === line)
        .sort((a, b) => (a.name ?? a.station_id).localeCompare(b.name ?? b.station_id)),
    [stations, line],
  );
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <label className="label">
        Line
        <select className="field" value={line} onChange={(e) => setLine(e.target.value)} name="line">
          {LINES.map((l) => (
            <option key={l}>{l}</option>
          ))}
        </select>
      </label>
      <label className="label">
        From
        <select className="field" name="origin" defaultValue={origin} key={`o-${line}`} required>
          {onLine.map((s) => (
            <option key={s.station_id} value={s.station_id}>
              {s.name ?? s.station_id}
            </option>
          ))}
        </select>
      </label>
      <label className="label">
        To
        <select
          className="field"
          name="destination"
          defaultValue={destination ?? onLine[1]?.station_id}
          key={`d-${line}`}
          required
        >
          {onLine.map((s) => (
            <option key={s.station_id} value={s.station_id}>
              {s.name ?? s.station_id}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
