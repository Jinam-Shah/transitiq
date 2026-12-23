import { Accessibility, Bus, Footprints, ShieldCheck, Ship, TrainFront, TramFront } from "lucide-react";
import { BoardLive } from "@/components/BoardLive";
import { Countdown } from "@/components/Countdown";
import { RouteChip } from "@/components/LineDots";
import { clockTime, dayLabel } from "@/lib/format";
import { ROUTE_BY_ID } from "@/lib/network";
import type { AccessAlert, Journey, JourneyLeg } from "@/lib/types";

type Ride = Extract<JourneyLeg, { kind: "ride" }>;

export function rideLabel(leg: Ride): string {
  if (ROUTE_BY_ID[leg.route_id]) return ROUTE_BY_ID[leg.route_id].short;
  if (leg.route_short) return leg.route_short;
  if (leg.mode === "commuter_rail") return "CR";
  return (leg.route_name ?? leg.route_id).slice(0, 4);
}

export function rideName(leg: Ride): string {
  if (ROUTE_BY_ID[leg.route_id]) return ROUTE_BY_ID[leg.route_id].name;
  if (leg.mode === "bus") return `Bus ${leg.route_short ?? leg.route_id}`;
  if (leg.mode === "silver_line") return `Silver Line ${leg.route_short ?? ""}`.trim();
  return leg.route_name ?? leg.route_id;
}

const MODE_ICON = { bus: Bus, silver_line: Bus, subway: TrainFront, light_rail: TramFront, commuter_rail: TrainFront, ferry: Ship, other: Bus };

/** One option, start to finish: each walk and ride with times, stops and where to change. */
export function JourneyCard({
  j,
  fromLabel,
  toLabel,
  live = false,
  title,
  access = [],
  actions,
}: {
  j: Journey;
  fromLabel: string;
  toLabel: string;
  live?: boolean;
  title?: string;
  access?: AccessAlert[];
  actions?: React.ReactNode;
}) {
  const extra = j.reliability.extra_minutes;
  const firstRide = j.legs.find((l): l is Ride => l.kind === "ride");
  const stations = new Set(
    j.legs.flatMap((l) => (l.kind === "ride" ? [l.from.station_id, l.to.station_id] : [])).filter(Boolean) as string[],
  );
  const outages = access.filter((a) => a.stops.some((s) => stations.has(s)));
  return (
    <article className="card space-y-5 p-0" data-testid="journey">
      <div className="rounded-t-2xl bg-gradient-to-br from-brand-900 to-brand-700 p-5 text-white">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-brand-100">
            {title ? <b className="text-white">{title} · </b> : null}
            {dayLabel(j.depart)}
          </p>
          <Countdown to={j.depart} />
        </div>
        <p className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">
          {clockTime(j.depart)} → {clockTime(j.arrive)}
        </p>
        <p className="mt-1 text-brand-100">
          {j.minutes} min · {j.transfers === 0 ? "no changes" : j.transfers === 1 ? "1 change" : `${j.transfers} changes`} · {j.walk_minutes} min walking
        </p>
        {extra > 0 && (
          <p className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-3 py-1.5 text-sm">
            <ShieldCheck size={16} /> To be safe, leave by <b>{clockTime(j.reliability.safe_depart)}</b> (subway delays: +{extra} min)
          </p>
        )}
      </div>
      <ol className="space-y-0 px-5 pb-2">
        <li className="flex gap-3 pb-3">
          <span className="mt-1 h-3.5 w-3.5 shrink-0 rounded-full border-[3px] border-slate-400 bg-white" />
          <p className="text-sm font-semibold">{fromLabel}</p>
        </li>
        {j.legs.map((leg, i) =>
          leg.kind === "walk" ? (
            <li key={i} className="relative flex gap-3 pb-3">
              <span className="absolute bottom-0 left-[6px] top-0 border-l-2 border-dashed border-slate-300" aria-hidden="true" />
              <span className="relative z-10 mt-0.5 rounded-full bg-white p-0.5 text-slate-500"><Footprints size={12} /></span>
              <p className="text-sm text-slate-600">
                Walk {leg.minutes} min
                {leg.to && "name" in leg.to && leg.to.name ? ` to ${leg.to.name}` : leg.from && "name" in leg.from && leg.from.name && i === j.legs.length - 1 ? " to your destination" : ""}
              </p>
            </li>
          ) : (
            <li key={i} className="relative flex gap-3 pb-3">
              <span className="absolute bottom-0 left-[5px] top-5 w-1 rounded" style={{ background: leg.color }} aria-hidden="true" />
              <span className="relative z-10 mt-1 h-3.5 w-3.5 shrink-0 rounded-full border-[3px] bg-white" style={{ borderColor: leg.color }} />
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-semibold">
                  {leg.from.name} <span className="font-normal text-slate-500">· {clockTime(leg.depart)}</span>
                </p>
                <div className="mt-1.5 flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 px-3 py-2">
                  <RouteChip label={rideLabel(leg)} color={leg.color} text={leg.text_color} title={rideName(leg)} />
                  {(() => {
                    const Icon = MODE_ICON[leg.mode] ?? Bus;
                    return <Icon size={15} className="text-slate-500" />;
                  })()}
                  <span>
                    <b>{rideName(leg)}</b> toward {leg.headsign}
                  </span>
                </div>
                <p className="mt-1 text-slate-500">
                  {leg.minutes} min · {leg.stops} {leg.stops === 1 ? "stop" : "stops"}
                  {leg.reliability && leg.reliability.extra_minutes >= 1 ? ` · can run ${Math.round(leg.reliability.extra_minutes)} min late` : ""}
                </p>
                {live && leg === firstRide && leg.from.stop_id && (
                  <BoardLive stop={leg.from.stop_id} route={leg.route_id} direction={leg.direction_id} />
                )}
                <p className="mt-2 font-semibold">
                  {leg.to.name} <span className="font-normal text-slate-500">· {clockTime(leg.arrive)}</span>
                </p>
              </div>
            </li>
          ),
        )}
        {j.legs[j.legs.length - 1]?.kind === "ride" ? null : (
        <li className="flex gap-3">
          <span className="mt-1 h-3.5 w-3.5 shrink-0 rounded-full border-[3px] border-slate-800 bg-slate-800" />
          <p className="text-sm font-semibold">
            {toLabel} <span className="font-normal text-slate-500">· {clockTime(j.arrive)}</span>
          </p>
        </li>
        )}
      </ol>
      {(outages.length > 0 || actions) && (
        <div className="space-y-3 px-5 pb-5">
          {outages.length > 0 && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
              <p className="font-semibold">
                <Accessibility size={15} className="inline align-[-2px]" /> Elevator or escalator out on this trip
              </p>
              <ul className="mt-1 list-disc pl-5">
                {outages.slice(0, 4).map((a) => <li key={a.alert_id}>{a.header}</li>)}
              </ul>
            </div>
          )}
          {actions && <div className="flex flex-wrap items-center justify-end gap-3">{actions}</div>}
        </div>
      )}
    </article>
  );
}

/** The tab for one option: times, length, and the chain of vehicles. */
export function JourneySummary({ j, best }: { j: Journey; best?: boolean }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className={`text-xs font-semibold uppercase tracking-wide ${best ? "text-emerald-700" : "text-slate-500"}`}>
          {best ? "Best" : j.transfers === 0 ? "No changes" : `${j.transfers} change${j.transfers > 1 ? "s" : ""}`}
        </span>
        <span className="text-sm font-semibold text-slate-900">{j.minutes} min</span>
      </div>
      <p className="font-semibold text-slate-900">
        {clockTime(j.depart)} → {clockTime(j.arrive)}
      </p>
      <div className="flex flex-wrap items-center gap-1 text-slate-400">
        {j.legs
          .filter((l): l is Ride => l.kind === "ride")
          .map((leg, i) => (
            <span key={i} className="flex items-center gap-1">
              {i > 0 && <span aria-hidden="true">›</span>}
              <RouteChip label={rideLabel(leg)} color={leg.color} text={leg.text_color} title={rideName(leg)} />
            </span>
          ))}
        {j.legs.every((l) => l.kind === "walk") && (
          <span className="flex items-center gap-1 text-sm text-slate-600"><Footprints size={14} /> Walk</span>
        )}
      </div>
    </div>
  );
}
