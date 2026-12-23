"use client";

import { useState } from "react";
import { ArrowUpDown, Search, SlidersHorizontal } from "lucide-react";
import { StopPicker } from "@/components/StopPicker";
import type { PlanValues } from "@/lib/plan";
import type { Place } from "@/lib/types";

const MODES = [
  ["now", "Leave now"],
  ["depart", "Leave at"],
  ["arrive", "Arrive by"],
] as const;
const WALKS = [0, 2, 5, 8, 10, 15, 20];

/** From and To (any MBTA station or stop), when, and the advanced settings. GET -> /plan. */
export function PlanForm({
  values,
  from,
  to,
  days,
}: {
  values: PlanValues;
  from?: Place | null;
  to?: Place | null;
  days: { value: string; label: string }[];
}) {
  const [mode, setMode] = useState(values.mode);
  const [ends, setEnds] = useState({ from: from ?? null, to: to ?? null, k: 0 });
  const advanced = values.walk_to !== "0" || values.walk_from !== "0" || values.confidence !== "0.9";
  return (
    <form action="/plan" method="get" className="space-y-4">
      <div className="grid items-end gap-3 sm:grid-cols-[1fr_auto_1fr]">
        <StopPicker key={`f${ends.k}`} name="from" label="From" initial={ends.from} nearMe placeholder="Where are you starting?" />
        <button
          type="button"
          className="btn-secondary mb-0.5 h-[46px] justify-self-center px-3"
          aria-label="Swap from and to"
          onClick={() => setEnds((e) => ({ from: e.to, to: e.from, k: e.k + 1 }))}
        >
          <ArrowUpDown size={18} className="sm:rotate-90" />
        </button>
        <StopPicker key={`t${ends.k}`} name="to" label="To" initial={ends.to} placeholder="Where to?" />
      </div>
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
            <select className="field mt-0 w-auto" name="day" defaultValue={values.day} aria-label="Day">
              {days.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
            </select>
            <input className="field mt-0 w-32" type="time" name="time" defaultValue={values.time} required aria-label="Time" />
          </>
        )}
        <button className="btn ml-auto px-6" type="submit">
          <Search size={16} /> Find routes
        </button>
      </div>
      <details className="group rounded-xl bg-slate-50 px-3 py-2" open={advanced}>
        <summary className="flex cursor-pointer list-none items-center gap-1.5 text-sm font-medium text-slate-600">
          <SlidersHorizontal size={15} /> Advanced
          <span className="font-normal text-slate-400">· walking and margin</span>
        </summary>
        <div className="mt-3 grid gap-3 pb-1 sm:grid-cols-3">
          <label className="label">
            Walk to the first station
            <select className="field" name="walk_to" defaultValue={values.walk_to}>
              {WALKS.map((m) => <option key={m} value={m}>{m ? `${m} min` : "None"}</option>)}
            </select>
          </label>
          <label className="label">
            Walk after the last station
            <select className="field" name="walk_from" defaultValue={values.walk_from}>
              {WALKS.map((m) => <option key={m} value={m}>{m ? `${m} min` : "None"}</option>)}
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
      </details>
    </form>
  );
}
