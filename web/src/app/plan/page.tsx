import Link from "next/link";
import { Suspense } from "react";
import { Star } from "lucide-react";
import { ApiProblem } from "@/components/ApiProblem";
import { LivePredictions } from "@/components/LivePredictions";
import { JourneyForm } from "@/components/JourneyForm";
import { JourneyResults } from "@/components/JourneyResults";
import { PlanForm } from "@/components/PlanForm";
import { SweetSpotChart } from "@/components/SweetSpotChart";
import { TripCard, TripSummary } from "@/components/TripCard";
import { TripOptions } from "@/components/TripOptions";
import { api } from "@/lib/api";
import { nextDays } from "@/lib/format";
import type { Station } from "@/lib/network";
import { planValues, tripsQuery, type Search } from "@/lib/plan";
import { plannerStations, stationNames } from "@/lib/stations";
import { ApiError } from "@/lib/api";
import { bostonLocal, roundedNow } from "@/lib/format";
import type { AccessAlert, JourneysResponse, SweetSpot, Trip, TripOptionsResponse } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata = { title: "Plan a trip" };

/** Arrival times around the chosen one for the sweet-spot chart: 2 h before to 1 h after. */
function chartWindow(day: string, time: string) {
  const [h, m] = time.split(":").map(Number);
  const t = h * 60 + m;
  const clamp = (v: number) => Math.min(Math.max(v, 5 * 60), 23 * 60 + 45);
  const start = clamp(Math.floor((t - 120) / 15) * 15);
  const end = clamp(Math.max(start + 60, Math.floor((t + 60) / 15) * 15));
  const hhmm = (v: number) => `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(v % 60).padStart(2, "0")}`;
  return { day, start: hhmm(start), end: hhmm(end) };
}

function Tabs({ kind }: { kind: "anywhere" | "subway" }) {
  return (
    <nav className="seg" aria-label="Planner">
      {[
        ["anywhere", "/plan", "Anywhere"],
        ["subway", "/plan?kind=subway", "Subway stations"],
      ].map(([k, href, label]) => (
        <Link key={k} href={href} className={`rounded-lg px-3 py-1.5 font-medium no-underline hover:no-underline ${kind === k ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"}`}>
          {label}
        </Link>
      ))}
    </nav>
  );
}

export default async function PlanPage({ searchParams }: { searchParams: Promise<Search> }) {
  const sp = await searchParams;
  let stations: Station[];
  try {
    stations = await plannerStations();
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const subway = sp.kind === "subway" || "origin" in sp || "destination" in sp || "arrive_by" in sp;
  if (!subway) return <Anywhere sp={sp} stations={stations} />;
  const names = stationNames(stations);
  const v = planValues(sp);
  const submitted = "origin" in sp && "destination" in sp;
  let options: Trip[] = [];
  let access: AccessAlert[] = [];
  let problem: string | null = null;
  if (submitted && (!v.origin || !v.destination)) problem = "Pick both stations from the suggestions.";
  else if (submitted && v.origin === v.destination) problem = "From and To are the same station.";
  else if (submitted) {
    try {
      options = (await api<TripOptionsResponse>("v1/planner/trips", tripsQuery(v), 60)).options;
      const ids = [...new Set(options.flatMap((t) => t.legs.flatMap((l) => [l.origin, l.destination])))].slice(0, 20);
      access = await api<{ data: AccessAlert[] }>("v1/live/accessibility", { station: ids }, 120)
        .then((r) => r.data)
        .catch(() => []);
    } catch (e) {
      problem = e instanceof Error ? e.message : String(e);
    }
  }
  const saveHref = (t: Trip) =>
    `/commutes?${new URLSearchParams({
      origin: t.origin,
      destination: t.destination,
      arrive: v.mode === "arrive" ? v.time : t.arrive_by.slice(11, 16),
      walk_to: v.walk_to,
      walk_from: v.walk_from,
      confidence: v.confidence,
    })}#add`;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-bold tracking-tight">Plan a trip</h1>
        <Tabs kind="subway" />
      </div>
      <div className="card">
        <PlanForm stations={stations} values={v} days={nextDays(7)} />
      </div>
      {problem && <div className="card border-amber-300 bg-amber-50 text-sm text-amber-950">{problem}</div>}
      {options.length > 0 && (
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <TripOptions tabs={options.map((t, i) => <TripSummary key={i} trip={t} />)}>
            {options.map((t, i) => (
              <TripCard
                key={i}
                trip={t}
                names={names}
                walkTo={Number(v.walk_to)}
                walkFrom={Number(v.walk_from)}
                access={access}
                actions={
                  <Link href={saveHref(t)} className="btn-secondary">
                    <Star size={16} /> Save to My trips
                  </Link>
                }
              />
            ))}
          </TripOptions>
          <div className="space-y-6">
            <section className="card">
              <h2 className="mb-2 font-semibold">Next trains at {names[options[0].origin]}</h2>
              <LivePredictions stop={options[0].origin} compact />
            </section>
            {v.mode === "arrive" && (
              <Suspense fallback={<div className="card h-64 animate-pulse bg-slate-100" aria-label="Working out the best time to go" />}>
                <BestTime
                  params={{ origin: v.origin!, destination: v.destination!, confidence: v.confidence, walk_to_minutes: v.walk_to, walk_from_minutes: v.walk_from }}
                  day={v.day}
                  time={v.time}
                />
              </Suspense>
            )}
          </div>
        </div>
      )}
      {!submitted && (
        <div className="grid gap-3 sm:grid-cols-3">
          {[
            ["place-lngmd", "place-alfcl", "Longwood Medical Area → Alewife"],
            ["place-hsmnl", "place-river", "Heath Street → Riverside"],
            ["place-forhl", "place-aport", "Forest Hills → Airport"],
          ].map(([o, d, label]) => (
            <Link key={label} className="card card-hover no-underline" href={`/plan?origin=${o}&destination=${d}&mode=now`}>
              <p className="eyebrow">Try</p>
              <p className="font-semibold text-slate-900">{label}</p>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/** Streams in after the trip: a dozen plans take a few seconds, the trip itself does not wait. */
async function BestTime({ params, day, time }: { params: Record<string, string>; day: string; time: string }) {
  const w = chartWindow(day, time);
  try {
    const data = await api<SweetSpot>("v1/planner/sweet-spot", { ...params, day: w.day, start: w.start, end: w.end, step_minutes: 15 }, 600);
    return <SweetSpotChart data={data} chosen={`${day}T${time}`} />;
  } catch {
    return null;
  }
}

/** Door to door, any mode: addresses, stations or Google Maps links (D-037). */
async function Anywhere({ sp, stations }: { sp: Search; stations: Station[] }) {
  const days = nextDays(7);
  const mode = (["now", "depart", "arrive"] as const).find((m) => m === sp.mode) ?? "now";
  const values = {
    from: sp.from ?? "",
    to: sp.to ?? "",
    mode,
    day: sp.day && /^\d{4}-\d{2}-\d{2}$/.test(sp.day) ? sp.day : days[0].value,
    time: sp.time && /^\d{2}:\d{2}$/.test(sp.time) ? sp.time : mode === "arrive" ? "09:00" : roundedNow(),
  };
  let data: JourneysResponse | null = null;
  let problem: string | null = null;
  if (values.from && values.to) {
    const when =
      mode === "now" ? { depart_at: bostonLocal() } : mode === "depart" ? { depart_at: `${values.day}T${values.time}` } : { arrive_by: `${values.day}T${values.time}` };
    try {
      data = await api<JourneysResponse>("v1/journeys", { from: values.from, to: values.to, ...when }, 30);
      if (!data.options.length) problem = "No way to make this trip at that time. Try another time, or a place closer to a stop.";
    } catch (e) {
      problem = e instanceof ApiError && e.status === 503 ? "The MBTA timetable is still loading. Try again in a minute." : e instanceof Error ? e.message : String(e);
    }
  }
  const replan = (field: "from" | "to", alt: { lat: number; lon: number }) =>
    `/plan?${new URLSearchParams({ ...values, [field]: `${alt.lat.toFixed(5)},${alt.lon.toFixed(5)}` })}`;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-bold tracking-tight">Plan a trip</h1>
        <Tabs kind="anywhere" />
      </div>
      <div className="card">
        <JourneyForm stations={stations} values={values} days={days} />
      </div>
      {problem && <div className="card border-amber-300 bg-amber-50 text-sm text-amber-950">{problem}</div>}
      {!values.from && !values.to && (
        <div className="grid gap-3 sm:grid-cols-3">
          {[
            ["Longwood Medical Area", "Burlington Mall Road, Burlington", "LMA → Burlington Mall"],
            ["Harvard Square", "Fenway Park", "Harvard Square → Fenway Park"],
            ["South Station", "Logan Airport Terminal B", "South Station → Logan Airport"],
          ].map(([f, t, label]) => (
            <Link key={label} className="card card-hover no-underline" href={`/plan?${new URLSearchParams({ from: f, to: t, mode: "now" })}`}>
              <p className="eyebrow">Try</p>
              <p className="font-semibold text-slate-900">{label}</p>
            </Link>
          ))}
        </div>
      )}
      {data && data.options.length > 0 && (
        <>
          <p className="text-sm text-slate-600">
            <b>{data.from.label}</b> → <b>{data.to.label}</b>
            {(["from", "to"] as const).map((f) =>
              data![f].alternatives.length ? (
                <span key={f} className="ml-2">
                  · Not the right {f === "from" ? "start" : "destination"}?{" "}
                  {data![f].alternatives.map((a, i) => (
                    <Link key={i} href={replan(f, a)} className="mr-2">{a.label.split(",").slice(0, 2).join(",")}</Link>
                  ))}
                </span>
              ) : null,
            )}
          </p>
          <JourneyResults data={data} live={mode === "now"} />
          <p className="text-xs text-slate-500">
            Times from the MBTA schedule, live departures for your first ride when leaving now. Subway delays from a year of real trips.
          </p>
        </>
      )}
    </div>
  );
}
