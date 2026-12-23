"use client";

import { useId, useMemo, useRef, useState } from "react";
import { ArrowUpDown, MapPin, X } from "lucide-react";
import { LineDots } from "@/components/LineDots";
import { searchStations, type Station } from "@/lib/network";

/**
 * Type-ahead station picker (WAI-ARIA combobox). Suggestions appear after the first letter,
 * ranked by name, then word, then common nicknames ("LMA", "DTX", "Gov Center"). Submits the
 * station id in a hidden input called `name`.
 */
export function StationSearch({
  stations,
  name,
  label,
  placeholder = "Start typing a station…",
  defaultValue,
  onSelect,
  autoFocus,
}: {
  stations: Station[];
  name: string;
  label: string;
  placeholder?: string;
  defaultValue?: string;
  onSelect?: (s: Station | null) => void;
  autoFocus?: boolean;
}) {
  const initial = stations.find((s) => s.id === defaultValue) ?? null;
  const [selected, setSelected] = useState<Station | null>(initial);
  const [text, setText] = useState(initial?.name ?? "");
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(0);
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const matches = useMemo(() => searchStations(stations, text), [stations, text]);

  function choose(s: Station | null) {
    setSelected(s);
    setText(s?.name ?? "");
    setOpen(false);
    onSelect?.(s);
  }

  return (
    <div className="relative">
      <label className="label" htmlFor={`${id}-input`}>
        {label}
      </label>
      <div className="relative">
        <MapPin size={18} className="pointer-events-none absolute left-3 top-1/2 mt-0.5 -translate-y-1/2 text-slate-400" />
        <input
          ref={input}
          id={`${id}-input`}
          className="field pl-9 pr-9"
          role="combobox"
          aria-expanded={open && matches.length > 0}
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          aria-activedescendant={open && matches[cursor] ? `${id}-opt-${cursor}` : undefined}
          autoComplete="off"
          autoFocus={autoFocus}
          placeholder={placeholder}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setSelected(null);
            setOpen(true);
            setCursor(0);
            onSelect?.(null);
          }}
          onFocus={() => text && !selected && setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setOpen(true);
              setCursor((c) => Math.min(c + 1, matches.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setCursor((c) => Math.max(c - 1, 0));
            } else if (e.key === "Enter" && open && matches[cursor]) {
              e.preventDefault();
              choose(matches[cursor]);
            } else if (e.key === "Escape") {
              setOpen(false);
            }
          }}
        />
        {text && (
          <button
            type="button"
            className="absolute right-2 top-1/2 mt-0.5 -translate-y-1/2 rounded-md p-1 text-slate-400 hover:bg-slate-100"
            aria-label={`Clear ${label}`}
            onClick={() => {
              choose(null);
              input.current?.focus();
            }}
          >
            <X size={16} />
          </button>
        )}
      </div>
      <input type="hidden" name={name} value={selected?.id ?? ""} />
      {open && matches.length > 0 && (
        <ul
          id={`${id}-list`}
          role="listbox"
          className="absolute z-[1300] mt-1 max-h-80 w-full overflow-auto rounded-xl border border-slate-200 bg-white py-1 shadow-lg"
        >
          {matches.map((s, i) => (
            <li
              key={s.id}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === cursor}
              className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-[15px] ${
                i === cursor ? "bg-brand-50" : ""
              }`}
              onMouseDown={(e) => {
                e.preventDefault();
                choose(s);
              }}
              onMouseEnter={() => setCursor(i)}
            >
              <span>{s.name}</span>
              <LineDots lines={s.lines} />
            </li>
          ))}
        </ul>
      )}
      {open && text.length > 0 && matches.length === 0 && (
        <p className="absolute z-[1300] mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-500 shadow-lg">
          No subway station matches &ldquo;{text}&rdquo;.
        </p>
      )}
    </div>
  );
}

/** From and To with a swap button; used by the planner, the home screen and saved trips. */
export function FromTo({ stations, origin, destination, stacked = false }: {
  stations: Station[];
  origin?: string;
  destination?: string;
  stacked?: boolean;
}) {
  const [pair, setPair] = useState({ o: origin, d: destination, k: 0 });
  return (
    <div className={`grid items-end gap-3 ${stacked ? "" : "sm:grid-cols-[1fr_auto_1fr]"}`}>
      <StationSearch key={`o${pair.k}`} stations={stations} name="origin" label="From" defaultValue={pair.o}
        onSelect={(s) => setPair((p) => ({ ...p, o: s?.id }))} />
      <button
        type="button"
        className="btn-secondary mb-0.5 h-[46px] justify-self-center px-3"
        aria-label="Swap from and to"
        title="Swap"
        onClick={() => setPair((p) => ({ o: p.d, d: p.o, k: p.k + 1 }))}
      >
        <ArrowUpDown size={18} className={stacked ? "" : "sm:rotate-90"} />
      </button>
      <StationSearch key={`d${pair.k}`} stations={stations} name="destination" label="To" defaultValue={pair.d}
        onSelect={(s) => setPair((p) => ({ ...p, d: s?.id }))} />
    </div>
  );
}
