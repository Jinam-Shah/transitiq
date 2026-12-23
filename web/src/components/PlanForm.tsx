"use client";

import { useState } from "react";
import { ChevronDown, Search } from "lucide-react";
import { FromTo } from "@/components/StationSearch";
import type { Station } from "@/lib/network";

export type PlanValues = {
  origin?: string;
  destination?: string;
  mode: "now" | "depart" | "arrive";
  day: string;
  time: string;
  walk_to: string;
  walk_from: string;
  confidence: string;
};

const MODES = [
  ["now", "Leave now"],
  ["depart", "Leave at"],
  ["arrive", "Arrive by"],
] as const;
const WALKS = [0, 2, 5, 8, 10, 15, 20];

/** From, To, when, and (folded away) walking and how much margin you want. GET -> /plan. */
export function PlanForm({
  stations,
  values,
  days,
  compact = false,
}: {
  stations: Station[];
  values: PlanValues;
  days: { value: string; label: string }[];
  compact?: boolean;
}) {
  const [mode, setMode] = useState(values.mode);
  const options = (
    <div className="grid gap-3 sm:grid-cols-3">
      <label className="label">
        Walk to the first station
        <select className="field" name="walk_to" defaultValue={values.walk_to}>
          {WALKS.map((m) => (
            <option key={m} value={m}>{m ? `${m} min` : "I'm already there"}</option>
          ))}
        </select>
      </label>
      <label className="label">
        Walk after the last station
        <select className="field" name="walk_from" defaultValue={values.walk_from}>
          {WALKS.map((m) => (
            <option key={m} value={m}>{m ? `${m} min` : "None"}</option>
          ))}
        </select>
      </label>
      <label className="label">
        Margin
        <select className="field" name="confidence" defaultValue={values.confidence}>
          <option value="0.8">Normal: on time 8 days in 10</option>
          <option value="0.9">Safe: 9 days in 10</option>
          <option value="0.95">Extra safe: 19 days in 20</option>
        </select>
      </label>
    </div>
  );
  return (
    <form action="/plan" method="get" className="space-y-4">
      <FromTo stations={stations} origin={values.origin} destination={values.destination} />
      <div className="flex flex-wrap items-end gap-3">
        <div className="seg" role="radiogroup" aria-label="When">
          {MODES.map(([v, label]) => (
            <label key={v}>
              <input type="radio" name="mode" value={v} checked={mode === v} onChange={() => setMode(v)} />
              {label}
            </label>
          ))}
        </div>
        {mode !== "now" && (
          <>
            <label className="label">
              <span className="sr-only">Day</span>
              <select className="field mt-0" name="day" defaultValue={values.day}>
                {days.map((d) => (
                  <option key={d.value} value={d.value}>{d.label}</option>
                ))}
              </select>
            </label>
            <label className="label">
              <span className="sr-only">Time</span>
              <input className="field mt-0 w-32" type="time" name="time" defaultValue={values.time} required />
            </label>
          </>
        )}
        {!compact && (
          <button className="btn ml-auto px-6" type="submit">
            <Search size={16} /> Find routes
          </button>
        )}
      </div>
      {compact ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <details className="group">
            <summary className="flex cursor-pointer list-none items-center gap-1 text-sm font-medium text-slate-600">
              Walking and margin <ChevronDown size={16} className="transition group-open:rotate-180" />
            </summary>
            <div className="mt-3">{options}</div>
          </details>
          <button className="btn px-6" type="submit">
            <Search size={16} /> Find routes
          </button>
        </div>
      ) : (
        options
      )}
    </form>
  );
}
