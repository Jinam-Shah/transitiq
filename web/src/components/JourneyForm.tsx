"use client";

import { useState } from "react";
import { ArrowUpDown, Search } from "lucide-react";
import { PlaceInput } from "@/components/PlaceInput";
import type { Station } from "@/lib/network";

export type JourneyValues = { from: string; to: string; mode: "now" | "depart" | "arrive"; day: string; time: string };

const MODES = [
  ["now", "Leave now"],
  ["depart", "Leave at"],
  ["arrive", "Arrive by"],
] as const;

/** From and To anywhere (addresses, stations, Google Maps links), and when. GET -> /plan. */
export function JourneyForm({ stations, values, days }: { stations: Station[]; values: JourneyValues; days: { value: string; label: string }[] }) {
  const [mode, setMode] = useState(values.mode);
  const [pair, setPair] = useState({ from: values.from, to: values.to, k: 0 });
  return (
    <form action="/plan" method="get" className="space-y-4">
      <div className="grid items-end gap-3 sm:grid-cols-[1fr_auto_1fr]">
        <PlaceInput key={`f${pair.k}`} name="from" label="From" stations={stations} defaultValue={pair.from} locate />
        <button
          type="button"
          className="btn-secondary mb-0.5 h-[46px] justify-self-center px-3"
          aria-label="Swap from and to"
          onClick={(e) => {
            const form = e.currentTarget.form!;
            const f = (form.elements.namedItem("from") as HTMLInputElement).value;
            const t = (form.elements.namedItem("to") as HTMLInputElement).value;
            setPair((p) => ({ from: t, to: f, k: p.k + 1 }));
          }}
        >
          <ArrowUpDown size={18} className="sm:rotate-90" />
        </button>
        <PlaceInput key={`t${pair.k}`} name="to" label="To" stations={stations} defaultValue={pair.to} />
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
    </form>
  );
}
