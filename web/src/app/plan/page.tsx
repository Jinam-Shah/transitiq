import Link from "next/link";
import { Suspense } from "react";
import { JourneyResults } from "@/components/JourneyResults";
import { LivePredictions } from "@/components/LivePredictions";
import { PlanForm } from "@/components/PlanForm";
import { SweetSpotChart } from "@/components/SweetSpotChart";
import { api, ApiError } from "@/lib/api";
import { nextDays } from "@/lib/format";
import { bestTimeWindow, journeysQuery, planValues, type Search } from "@/lib/plan";
import type { AccessAlert, JourneysResponse, Place, SweetSpot } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata = { title: "Plan a trip" };

async function lookup(id?: string): Promise<Place | null> {
  if (!id) return null;
  return api<Place>("v1/places/lookup", { id }, 3600).catch(() => null);
}

export default async function PlanPage({ searchParams }: { searchParams: Promise<Search> }) {
  const sp = await searchParams;
  const v = planValues(sp);
  const [from, to] = await Promise.all([lookup(v.from), lookup(v.to)]);
  // the form always sends both; a link with only one ("Plan from here") just fills it in
  const submitted = ("from" in sp && "to" in sp) || ("origin" in sp && "destination" in sp);
  let data: JourneysResponse | null = null;
  let access: AccessAlert[] = [];
  let problem: string | null = null;
  if (submitted && (!v.from || !v.to)) problem = "Pick a station or stop from the suggestions for both From and To.";
  else if (submitted && v.from === v.to) problem = "From and To are the same place.";
  else if (submitted) {
    try {
      data = await api<JourneysResponse>("v1/journeys", journeysQuery(v), 30);
      if (!data.options.length) problem = "No MBTA trip between these at that time. Try another time.";
      const ids = [
        ...new Set(data.options.flatMap((o) => o.legs.flatMap((l) => (l.kind === "ride" ? [l.from.station_id, l.to.station_id] : [])))),
      ].filter(Boolean) as string[];
      access = await api<{ data: AccessAlert[] }>("v1/live/accessibility", { station: ids.slice(0, 20) }, 120)
        .then((r) => r.data)
        .catch(() => []);
    } catch (e) {
      problem =
        e instanceof ApiError && e.status === 503 ? "The MBTA timetable is still loading. Try again in a minute." : e instanceof Error ? e.message : String(e);
    }
  }
  const saveHrefs =
    data?.options.map((o) =>
      `/commutes?${new URLSearchParams({
        origin: data!.from.id,
        destination: data!.to.id,
        arrive: v.mode === "arrive" ? v.time : o.arrive.slice(11, 16),
        walk_to: v.walk_to,
        walk_from: v.walk_from,
        confidence: v.confidence,
      })}#add`,
    ) ?? [];
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold tracking-tight">Plan a trip</h1>
      <div className="card">
        <PlanForm values={v} from={from} to={to} days={nextDays(7)} />
      </div>
      {problem && <div className="card border-amber-300 bg-amber-50 text-sm text-amber-950">{problem}</div>}
      {data && data.options.length > 0 && (
        <>
          <JourneyResults data={data} live={v.mode === "now"} access={access} saveHrefs={saveHrefs} />
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="card">
              <h2 className="mb-3 font-semibold">Departures from {data.from.name}</h2>
              <LivePredictions stop={data.from.id} compact />
            </section>
            {v.mode === "arrive" && (
              <Suspense fallback={<div className="card h-64 animate-pulse bg-slate-100" aria-label="Working out the best time to go" />}>
                <BestTime from={data.from.id} to={data.to.id} day={v.day} time={v.time} walkTo={v.walk_to} walkFrom={v.walk_from} confidence={v.confidence} />
              </Suspense>
            )}
          </div>
          <p className="text-xs text-slate-500">
            Times from the MBTA schedule; live departures for your first ride when leaving now. Subway delays from a year of real trips.
          </p>
        </>
      )}
      {!submitted && (
        <div className="grid gap-3 sm:grid-cols-3">
          {[
            ["place-lngmd", "place-alfcl", "Longwood Medical Area → Alewife"],
            ["place-harsq", "place-kencl", "Harvard → Kenmore"],
            ["place-sstat", "place-aport", "South Station → Airport"],
          ].map(([f, t, label]) => (
            <Link key={label} className="card card-hover no-underline" href={`/plan?${new URLSearchParams({ from: f, to: t, mode: "now" })}`}>
              <p className="eyebrow">Try</p>
              <p className="font-semibold text-slate-900">{label}</p>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/** Streams in after the trip: a few seconds of searching, which the trip itself does not wait for. */
async function BestTime(props: { from: string; to: string; day: string; time: string; walkTo: string; walkFrom: string; confidence: string }) {
  const w = bestTimeWindow(props.time);
  try {
    const data = await api<SweetSpot>(
      "v1/journeys/best-time",
      {
        from: props.from,
        to: props.to,
        day: props.day,
        ...w,
        walk_to_minutes: props.walkTo,
        walk_from_minutes: props.walkFrom,
        confidence: props.confidence,
      },
      600,
    );
    return <SweetSpotChart data={data} chosen={`${props.day}T${props.time}`} />;
  } catch {
    return null;
  }
}
