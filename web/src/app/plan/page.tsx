import Link from "next/link";
import { Suspense } from "react";
import { Star } from "lucide-react";
import { ApiProblem } from "@/components/ApiProblem";
import { FromTo } from "@/components/StationSearch";
import { SweetSpotChart } from "@/components/SweetSpotChart";
import { TripCard } from "@/components/TripCard";
import { api } from "@/lib/api";
import { plannerStations, stationNames } from "@/lib/stations";
import type { AccessAlert, SweetSpot, Trip } from "@/lib/types";
import type { Station } from "@/lib/network";

export const dynamic = "force-dynamic";
export const metadata = { title: "Plan a trip" };

type Search = Promise<Record<string, string | undefined>>;

function defaultArrive(): string {
  // tomorrow 9:00 Boston time, as the API reads local times
  const d = new Date(Date.now() + 86_400_000).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  return `${d}T09:00`;
}

/** Arrival times around the chosen one for the sweet-spot chart: 2 h before to 1 h after. */
function chartWindow(arrive: string) {
  const [h, m] = arrive.slice(11, 16).split(":").map(Number);
  const t = h * 60 + m;
  const clamp = (v: number) => Math.min(Math.max(v, 5 * 60), 23 * 60 + 45);
  const start = clamp(Math.floor((t - 120) / 15) * 15);
  const end = clamp(Math.max(start + 60, Math.floor((t + 60) / 15) * 15));
  const hhmm = (v: number) => `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(v % 60).padStart(2, "0")}`;
  return { day: arrive.slice(0, 10), start: hhmm(start), end: hhmm(end) };
}

export default async function PlanPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  let stations: Station[];
  try {
    stations = await plannerStations();
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const names = stationNames(stations);
  const walkTo = Number(sp.walk_to_minutes ?? 5) || 0;
  const walkFrom = Number(sp.walk_from_minutes ?? 0) || 0;
  const confidence = sp.confidence ?? "0.9";
  let trip: Trip | null = null;
  let access: AccessAlert[] = [];
  let problem: string | null = null;
  const ready = sp.origin && sp.destination && sp.arrive_by;
  if (sp.origin === "" || sp.destination === "") problem = "Pick a station from the suggestions for both From and To.";
  else if (ready && sp.origin === sp.destination) problem = "From and To are the same station.";
  else if (ready) {
    const common = { origin: sp.origin, destination: sp.destination, confidence, walk_to_minutes: walkTo, walk_from_minutes: walkFrom };
    try {
      trip = await api<Trip>("v1/planner/trip", { ...common, arrive_by: sp.arrive_by }, 60);
      const ids = [...new Set(trip.legs.flatMap((l) => [l.origin, l.destination]))];
      access = await api<{ data: AccessAlert[] }>("v1/live/accessibility", { station: ids }, 120)
        .then((r) => r.data)
        .catch(() => []);
    } catch (e) {
      problem = e instanceof Error ? e.message : String(e);
    }
  }
  const saveHref =
    trip &&
    `/commutes?${new URLSearchParams({
      origin: trip.origin,
      destination: trip.destination,
      arrive: sp.arrive_by!.slice(11, 16),
      walk_to: String(walkTo),
      walk_from: String(walkFrom),
      confidence,
    })}#add`;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Plan a trip</h1>
        <p className="mt-1 text-slate-600">
          Any two subway stations, with changes. Leave-by times come from a year of real MBTA trips, not the timetable.
        </p>
      </div>
      <form className="card space-y-4" method="get">
        <FromTo stations={stations} origin={sp.origin} destination={sp.destination} />
        <div className="grid gap-3 sm:grid-cols-[1.4fr_1fr_1fr]">
          <label className="label">
            Arrive by
            <input className="field" type="datetime-local" name="arrive_by" required defaultValue={sp.arrive_by ?? defaultArrive()} />
          </label>
          <label className="label">
            Walk to the station
            <select className="field" name="walk_to_minutes" defaultValue={String(walkTo)}>
              {[0, 2, 5, 8, 10, 15, 20].map((m) => (
                <option key={m} value={m}>{m ? `${m} min` : "I'm there"}</option>
              ))}
            </select>
          </label>
          <label className="label">
            Walk at the end
            <select className="field" name="walk_from_minutes" defaultValue={String(walkFrom)}>
              {[0, 2, 5, 8, 10, 15, 20].map((m) => (
                <option key={m} value={m}>{m ? `${m} min` : "None"}</option>
              ))}
            </select>
          </label>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <fieldset>
            <legend className="label mb-1">How sure do you need to be?</legend>
            <div className="seg">
              {[
                ["0.8", "Usually (80%)"],
                ["0.9", "Reliably (90%)"],
                ["0.95", "Can't be late (95%)"],
              ].map(([v, label]) => (
                <label key={v}>
                  <input type="radio" name="confidence" value={v} defaultChecked={confidence === v} />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
          <button className="btn px-6" type="submit">Plan trip</button>
        </div>
      </form>
      {problem && <div className="card border-amber-300 bg-amber-50 text-sm text-amber-950">{problem}</div>}
      {trip && (
        <div className="grid gap-6 lg:grid-cols-[1.25fr_1fr]">
          <TripCard
            trip={trip}
            names={names}
            walkTo={walkTo}
            walkFrom={walkFrom}
            access={access}
            actions={
              <Link href={saveHref!} className="btn-secondary">
                <Star size={16} /> Save to My trips
              </Link>
            }
          />
          <div className="space-y-6">
            <Suspense fallback={<div className="card h-64 animate-pulse bg-slate-100" aria-label="Working out the best time to go" />}>
              <BestTime
                params={{ origin: trip.origin, destination: trip.destination, confidence, walk_to_minutes: walkTo, walk_from_minutes: walkFrom }}
                arriveBy={sp.arrive_by!}
              />
            </Suspense>
            <div className="card space-y-2 text-sm text-slate-600">
              <p className="font-semibold text-slate-900">How this works</p>
              <p>
                For each leg, a model trained on a year of MBTA trip records predicts how long waiting plus riding really takes at
                that hour, on that kind of day, in the forecast weather and with today&rsquo;s alerts. We plan backwards from your arrival
                time, with {trip.transfer_minutes} minutes for each change.
              </p>
              <p>
                &ldquo;{Math.round(trip.confidence * 100)}%&rdquo; means: leave at this time on 100 days like this one and you
                arrive on time on about {Math.round(trip.confidence * 100)} of them. With a change, each leg gets that margin, so
                the whole trip does at least as well.
              </p>
            </div>
          </div>
        </div>
      )}
      {!ready && !problem && (
        <div className="grid gap-3 sm:grid-cols-3">
          {[
            ["place-lngmd", "place-alfcl", "LMA → Alewife", "Green, change at Park Street to Red"],
            ["place-hsmnl", "place-river", "Heath St → Riverside", "E branch to D branch"],
            ["place-forhl", "place-aport", "Forest Hills → Airport", "Orange, change at State to Blue"],
          ].map(([o, d, label, how]) => (
            <Link key={label} className="card card-hover no-underline" href={`/plan?origin=${o}&destination=${d}&arrive_by=${defaultArrive()}&walk_to_minutes=5`}>
              <p className="eyebrow">Try</p>
              <p className="font-semibold text-slate-900">{label}</p>
              <p className="text-sm text-slate-500">{how}</p>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/** Streams in after the trip: a dozen plans take a few seconds, the trip itself does not wait. */
async function BestTime({ params, arriveBy }: { params: Record<string, string | number>; arriveBy: string }) {
  const w = chartWindow(arriveBy);
  try {
    const data = await api<SweetSpot>("v1/planner/sweet-spot", { ...params, day: w.day, start: w.start, end: w.end, step_minutes: 15 }, 600);
    return <SweetSpotChart data={data} chosen={arriveBy} />;
  } catch {
    return null;
  }
}
