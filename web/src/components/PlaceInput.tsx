"use client";

import { useEffect, useId, useState } from "react";
import { Bus, LocateFixed, MapPin, TrainFront, X } from "lucide-react";
import { searchStations, type Station } from "@/lib/network";

type Suggestion = { name: string; kind: "station" | "stop"; routes: string[] };

/**
 * A place: start typing and pick any MBTA station or stop (subway, bus, Silver Line, Commuter
 * Rail, ferry; suggested from the schedule as you type), or type an address, or use your
 * location. Submits the text; the server works out the point (D-037).
 */
export function PlaceInput({
  name,
  label,
  stations,
  defaultValue = "",
  placeholder = "Station, bus stop or address",
  locate = false,
}: {
  name: string;
  label: string;
  stations: Station[];
  defaultValue?: string;
  placeholder?: string;
  locate?: boolean;
}) {
  const [text, setText] = useState(defaultValue);
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(0);
  const [locating, setLocating] = useState(false);
  const id = useId();
  const [matches, setMatches] = useState<Suggestion[]>([]);
  useEffect(() => {
    const q = text.trim();
    if (q.length < 2 || /^https?:|^-?\d+\.\d+\s*,/.test(q)) {
      setMatches([]);
      return;
    }
    let live = true;
    const t = setTimeout(async () => {
      try {
        const res = await fetch(`/api/live?kind=suggest&q=${encodeURIComponent(q)}`);
        const body = res.ok ? await res.json() : { data: [] };
        if (live) setMatches(body.data ?? []);
      } catch {
        // offline or the API is down: subway stations from the page still work
        if (live) setMatches(searchStations(stations, q, 6).map((s) => ({ name: s.name, kind: "station", routes: s.lines })));
      }
    }, 150);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [text, stations]);

  function useMyLocation() {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setText(`${p.coords.latitude.toFixed(5)}, ${p.coords.longitude.toFixed(5)}`);
        setLocating(false);
        setOpen(false);
      },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  return (
    <div className="relative">
      <label className="label" htmlFor={`${id}-in`}>{label}</label>
      <div className="relative">
        <MapPin size={18} className="pointer-events-none absolute left-3 top-1/2 mt-0.5 -translate-y-1/2 text-slate-400" />
        <input
          id={`${id}-in`}
          name={name}
          className={`field pl-9 ${locate ? "pr-20" : "pr-9"}`}
          role="combobox"
          aria-expanded={open && matches.length > 0}
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          autoComplete="off"
          placeholder={placeholder}
          value={text}
          required
          onChange={(e) => {
            setText(e.target.value);
            setOpen(true);
            setCursor(0);
          }}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (!open || !matches.length) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setCursor((c) => Math.min(c + 1, matches.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setCursor((c) => Math.max(c - 1, 0));
            } else if (e.key === "Enter") {
              e.preventDefault();
              setText(matches[cursor].name);
              setOpen(false);
            } else if (e.key === "Escape") setOpen(false);
          }}
        />
        <span className="absolute right-2 top-1/2 mt-0.5 flex -translate-y-1/2 items-center gap-0.5">
          {text && (
            <button type="button" className="rounded-md p-1 text-slate-400 hover:bg-slate-100" aria-label={`Clear ${label}`} onClick={() => setText("")}>
              <X size={16} />
            </button>
          )}
          {locate && (
            <button
              type="button"
              className={`rounded-md p-1 hover:bg-slate-100 ${locating ? "animate-pulse text-brand-600" : "text-slate-500"}`}
              aria-label="Use my location"
              title="Use my location"
              onClick={useMyLocation}
            >
              <LocateFixed size={17} />
            </button>
          )}
        </span>
      </div>
      {open && matches.length > 0 && (
        <ul id={`${id}-list`} role="listbox" className="absolute z-[1300] mt-1 w-full overflow-auto rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
          {matches.map((s, i) => (
            <li
              key={`${s.kind}:${s.name}`}
              role="option"
              aria-selected={i === cursor}
              className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-[15px] ${i === cursor ? "bg-brand-50" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                setText(s.name);
                setOpen(false);
              }}
              onMouseEnter={() => setCursor(i)}
            >
              <span className="flex min-w-0 items-center gap-2">
                {s.kind === "station" ? <TrainFront size={15} className="shrink-0 text-slate-500" /> : <Bus size={15} className="shrink-0 text-slate-400" />}
                <span className="truncate">{s.name}</span>
              </span>
              <span className="flex shrink-0 gap-1">
                {s.routes.slice(0, 4).map((r) => (
                  <span key={r} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-700">{r}</span>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
