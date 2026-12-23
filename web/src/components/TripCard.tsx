import { Accessibility, ArrowRight, Clock, Footprints, Repeat } from "lucide-react";
import { Countdown } from "@/components/Countdown";
import { RouteChip } from "@/components/LineDots";
import { clockTime, dayLabel } from "@/lib/format";
import { LINE_COLOR, ROUTE_BY_ID, branchLetters, legName, towardLabel } from "@/lib/network";
import type { AccessAlert, Trip, TripLeg } from "@/lib/types";

function legChip(leg: TripLeg) {
  if (leg.line === "Green") {
    const letters = leg.routes.map((r) => r.slice(6)).sort();
    if (letters.length === 0) return <RouteChip label="GL" color={LINE_COLOR.Green} />;
    return (
      <span className="inline-flex gap-1">
        {letters.map((l) => (
          <RouteChip key={l} label={l} color={LINE_COLOR.Green} title={`Green Line ${l}`} />
        ))}
      </span>
    );
  }
  const r = ROUTE_BY_ID[leg.line];
  return <RouteChip label={r?.short ?? leg.line.slice(0, 2)} color={LINE_COLOR[leg.line] ?? "#64748b"} />;
}

function Dot({ color, hollow = false }: { color: string; hollow?: boolean }) {
  return (
    <span
      className="relative z-10 mt-1 block h-3.5 w-3.5 shrink-0 rounded-full border-[3px]"
      style={{ borderColor: color, background: hollow ? "#fff" : color }}
    />
  );
}

/** The planner's answer as a journey: when to leave, each leg, each change, and the spread. */
export function TripCard({
  trip,
  names,
  walkTo = 0,
  walkFrom = 0,
  access = [],
  title,
  actions,
}: {
  trip: Trip;
  names: Record<string, string>;
  walkTo?: number;
  walkFrom?: number;
  access?: AccessAlert[];
  title?: string;
  actions?: React.ReactNode;
}) {
  const name = (id: string) => names[id] ?? id;
  const share = Math.round(trip.confidence * 100);
  const buffer = trip.schedule.extra_buffer_minutes;
  const stationsOnTrip = new Set(trip.legs.flatMap((l) => [l.origin, l.destination]));
  const outages = access.filter((a) => a.stops.some((s) => stationsOnTrip.has(s)));
  return (
    <article className="card space-y-5 p-0" data-testid="trip">
      <div className="rounded-t-2xl bg-gradient-to-br from-brand-900 to-brand-700 p-5 text-white">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-brand-100">
            {title ? <b className="text-white">{title} · </b> : null}
            {dayLabel(trip.arrive_by)} · arrive by {clockTime(trip.arrive_by)}
          </p>
          <Countdown to={trip.leave_by} />
        </div>
        <p className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">Leave by {clockTime(trip.leave_by)}</p>
        <p className="mt-1 text-brand-100">
          {name(trip.origin)} <ArrowRight size={14} className="inline align-[-2px]" /> {name(trip.destination)} · on time{" "}
          {share >= 95 ? "19 days in 20" : share >= 90 ? "9 days in 10" : share >= 80 ? "8 days in 10" : "half the time"}
        </p>
        <div className="mt-4 grid grid-cols-3 gap-2 text-center">
          <Stat label="Typical" value={`${trip.door_to_door_minutes.typical} min`} />
          <Stat label="Bad day" value={`${trip.door_to_door_minutes.bad_day} min`} />
          <Stat label={trip.transfers === 1 ? "Change" : "Changes"} value={String(trip.transfers)} />
        </div>
      </div>

      <ol className="relative space-y-0 px-5">
        <li className="flex gap-3 pb-4">
          <Dot color="#94a3b8" hollow />
          <div className="text-sm">
            <p className="font-medium">Leave {clockTime(trip.leave_by)}</p>
            {walkTo > 0 && (
              <p className="text-slate-500">
                <Footprints size={14} className="inline align-[-2px]" /> Walk {walkTo} min to {name(trip.origin)}
              </p>
            )}
          </div>
        </li>
        {trip.legs.map((leg, i) => {
          const color = LINE_COLOR[leg.line] ?? "#64748b";
          const letters = branchLetters(leg.routes);
          return (
            <li key={i} className="relative flex gap-3 pb-4">
              <span className="absolute bottom-0 left-[5px] top-5 w-1 rounded" style={{ background: color }} aria-hidden="true" />
              <Dot color={color} />
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-semibold">
                  {name(leg.origin)}{" "}
                  <span className="font-normal text-slate-500">· on the platform by {clockTime(leg.board_by)}</span>
                </p>
                <div className="mt-1.5 flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 px-3 py-2">
                  {legChip(leg)}
                  <span>
                    <b>{legName(leg.line, leg.routes)}</b> {towardLabel(leg.line, leg.direction_id, leg.routes)}
                    {leg.line === "Green" && leg.routes.length > 1 && (
                      <span className="text-slate-500"> · take any {letters} train</span>
                    )}
                  </span>
                </div>
                <p className="mt-1.5 text-slate-500">
                  <Clock size={13} className="inline align-[-2px]" /> Wait + ride {Math.round(leg.journey_minutes.p50)}–
                  {Math.round(leg.journey_minutes[`p${share}` as keyof TripLeg["journey_minutes"]] ?? leg.journey_minutes.p90)} min
                  {leg.scheduled_headway_minutes ? ` · every ~${Math.round(leg.scheduled_headway_minutes)} min` : ""}
                </p>
                {i < trip.legs.length - 1 && (
                  <p className="mt-2 font-medium text-slate-700">
                    <Repeat size={14} className="inline align-[-2px]" /> Change at {name(leg.destination)} · {trip.transfer_minutes} min
                    to switch
                  </p>
                )}
              </div>
            </li>
          );
        })}
        <li className="flex gap-3 pb-5">
          <Dot color={LINE_COLOR[trip.legs[trip.legs.length - 1]?.line] ?? "#64748b"} />
          <div className="text-sm">
            <p className="font-semibold">
              {name(trip.destination)} <span className="font-normal text-slate-500">· arrive by {clockTime(trip.legs[trip.legs.length - 1]?.arrive_by)}</span>
            </p>
            {walkFrom > 0 && (
              <p className="text-slate-500">
                <Footprints size={14} className="inline align-[-2px]" /> Walk {walkFrom} min · there by {clockTime(trip.arrive_by)}
              </p>
            )}
          </div>
        </li>
      </ol>

      <div className="space-y-3 px-5 pb-5">
        {outages.length > 0 && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
            <p className="font-semibold">
              <Accessibility size={15} className="inline align-[-2px]" /> Elevator or escalator out on this trip
            </p>
            <ul className="mt-1 list-disc pl-5">
              {outages.slice(0, 4).map((a) => (
                <li key={a.alert_id}>{a.header}</li>
              ))}
            </ul>
          </div>
        )}
        {buffer !== null && trip.schedule.leave_by && (
          <p className="rounded-xl bg-slate-50 p-3 text-sm text-slate-700">
            {buffer > 0.5 ? (
              <>
                The timetable says <b>{clockTime(trip.schedule.leave_by)}</b>: real trips need{" "}
                <b>{Math.round(buffer)} min more</b>.
              </>
            ) : buffer < -0.5 ? (
              <>
                The timetable says {clockTime(trip.schedule.leave_by)}: you can leave {Math.round(-buffer)} min later.
              </>
            ) : (
              <>The timetable ({clockTime(trip.schedule.leave_by)}) is about right for this trip.</>
            )}
          </p>
        )}
        {actions && <div className="flex flex-wrap items-center justify-end gap-3">{actions}</div>}
      </div>
    </article>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-white/10 px-2 py-2">
      <p className="text-[11px] uppercase tracking-wide text-brand-100">{label}</p>
      <p className="text-lg font-semibold">{value}</p>
    </div>
  );
}

/** One line per option for the tabs: leave and arrive times, length, and the trains taken. */
export function TripSummary({ trip, label }: { trip: Trip & { label?: string }; label?: string }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className={`text-xs font-semibold uppercase tracking-wide ${label === "Best" ? "text-emerald-700" : "text-slate-500"}`}>
          {label ?? trip.label ?? "Option"}
        </span>
        <span className="text-sm font-semibold text-slate-900">{trip.door_to_door_minutes.typical} min</span>
      </div>
      <p className="font-semibold text-slate-900">
        {clockTime(trip.leave_by)} → {clockTime(trip.arrive_by)}
      </p>
      <div className="flex flex-wrap items-center gap-1 text-slate-400">
        {trip.legs.map((leg, i) => (
          <span key={i} className="flex items-center gap-1">
            {i > 0 && <span aria-hidden="true">›</span>}
            {legChip(leg)}
          </span>
        ))}
      </div>
    </div>
  );
}
