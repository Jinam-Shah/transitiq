"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Bus, LocateFixed, MapPin, TrainFront, X } from "lucide-react";
import type { Place } from "@/lib/types";

type Option = Place & { near?: boolean };

/**
 * Pick an MBTA station or stop (subway, bus, Silver Line, Commuter Rail, ferry). Suggestions
 * come from the schedule as you type. With `nearMe`, focusing the empty box asks for your
 * location once and offers the closest stops first; the location is used for that lookup only.
 * Submits the place id in a hidden input called `name` (D-038).
 */
export function StopPicker({
  name,
  label,
  initial,
  nearMe = false,
  placeholder = "Station or stop",
}: {
  name: string;
  label: string;
  initial?: Place | null;
  nearMe?: boolean;
  placeholder?: string;
}) {
  const [chosen, setChosen] = useState<Place | null>(initial ?? null);
  const [text, setText] = useState(initial?.name ?? "");
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(0);
  const [matches, setMatches] = useState<Option[]>([]);
  const [near, setNear] = useState<Option[] | null>(null);
  const [locating, setLocating] = useState<"idle" | "busy" | "denied">("idle");
  const asked = useRef(false);
  const id = useId();

  useEffect(() => {
    const q = text.trim();
    if (chosen || q.length < 2) {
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
        if (live) setMatches([]);
      }
    }, 150);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [text, chosen]);

  function findNearby() {
    if (!navigator.geolocation || locating === "busy") return;
    setLocating("busy");
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const res = await fetch(`/api/live?kind=nearby&lat=${pos.coords.latitude.toFixed(5)}&lon=${pos.coords.longitude.toFixed(5)}`);
          const body = res.ok ? await res.json() : { data: [] };
          setNear((body.data ?? []).map((p: Place) => ({ ...p, near: true })));
          setOpen(true);
        } finally {
          setLocating("idle");
        }
      },
      () => setLocating("denied"),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  }

  const list: Option[] = text.trim().length >= 2 && !chosen ? matches : near ?? [];
  const showNearHeading = list.length > 0 && list[0].near;

  function choose(p: Place | null) {
    setChosen(p);
    setText(p?.name ?? "");
    setOpen(false);
  }

  return (
    <div className="relative">
      <label className="label" htmlFor={`${id}-in`}>{label}</label>
      <div className="relative">
        <MapPin size={18} className="pointer-events-none absolute left-3 top-1/2 mt-0.5 -translate-y-1/2 text-slate-400" />
        <input
          id={`${id}-in`}
          className={`field pl-9 ${nearMe ? "pr-20" : "pr-9"}`}
          role="combobox"
          aria-expanded={open && list.length > 0}
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          autoComplete="off"
          placeholder={placeholder}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setChosen(null);
            setOpen(true);
            setCursor(0);
          }}
          onFocus={() => {
            setOpen(true);
            if (nearMe && !asked.current && !chosen && !text) {
              asked.current = true;
              findNearby();
            }
          }}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (!open || !list.length) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setCursor((c) => Math.min(c + 1, list.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setCursor((c) => Math.max(c - 1, 0));
            } else if (e.key === "Enter") {
              e.preventDefault();
              choose(list[cursor]);
            } else if (e.key === "Escape") setOpen(false);
          }}
        />
        <span className="absolute right-2 top-1/2 mt-0.5 flex -translate-y-1/2 items-center gap-0.5">
          {text && (
            <button type="button" className="rounded-md p-1 text-slate-400 hover:bg-slate-100" aria-label={`Clear ${label}`} onClick={() => choose(null)}>
              <X size={16} />
            </button>
          )}
          {nearMe && (
            <button
              type="button"
              className={`rounded-md p-1 hover:bg-slate-100 ${locating === "busy" ? "animate-pulse text-brand-600" : "text-slate-500"}`}
              aria-label="Stops near me"
              title="Stops near me"
              onClick={() => {
                asked.current = true;
                findNearby();
              }}
            >
              <LocateFixed size={17} />
            </button>
          )}
        </span>
      </div>
      <input type="hidden" name={name} value={chosen?.id ?? ""} />
      {open && list.length > 0 && (
        <ul id={`${id}-list`} role="listbox" className="absolute z-[1300] mt-1 max-h-96 w-full overflow-auto rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
          {showNearHeading && <li className="eyebrow px-3 pb-1 pt-2">Near you</li>}
          {list.map((p, i) => (
            <li
              key={`${p.id}`}
              role="option"
              aria-selected={i === cursor}
              className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-[15px] ${i === cursor ? "bg-brand-50" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                choose(p);
              }}
              onMouseEnter={() => setCursor(i)}
            >
              <span className="flex min-w-0 items-center gap-2">
                {p.kind === "station" ? <TrainFront size={15} className="shrink-0 text-slate-500" /> : <Bus size={15} className="shrink-0 text-slate-400" />}
                <span className="truncate">
                  {p.name}
                  {p.show_town && p.town ? <span className="text-slate-500"> · {p.town}</span> : null}
                  {p.near && p.walk_minutes ? <span className="text-slate-500"> · {p.walk_minutes} min walk</span> : null}
                </span>
              </span>
              <span className="flex shrink-0 gap-1">
                {p.routes.slice(0, 4).map((r) => (
                  <span key={r} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-700">{r}</span>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
      {open && nearMe && locating === "denied" && !text && (
        <p className="absolute z-[1300] mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-500 shadow-lg">
          Location is off, so no nearby stops. Type a station or stop name.
        </p>
      )}
    </div>
  );
}
