import { ApiProblem } from "@/components/ApiProblem";
import { LeaveByCard } from "@/components/LeaveByCard";
import { StationPicker } from "@/components/StationPicker";
import { api } from "@/lib/api";
import type { LeaveBy, PlannerStation } from "@/lib/types";

export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | undefined>>;

function defaultArrive(): string {
  // tomorrow 9:00 Boston time, as the API reads local times
  const now = new Date(Date.now() + 86_400_000);
  const d = now.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  return `${d}T09:00`;
}

export default async function PlanPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  let stations: PlannerStation[] = [];
  try {
    stations = await api<PlannerStation[]>("v1/planner/stations", {}, 3600);
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const names = Object.fromEntries(stations.map((s) => [s.station_id, s.name ?? s.station_id]));
  let result: LeaveBy | null = null;
  let problem: string | null = null;
  if (sp.origin && sp.destination && sp.arrive_by) {
    try {
      result = await api<LeaveBy>(
        "v1/planner/leave-by",
        {
          origin: sp.origin,
          destination: sp.destination,
          arrive_by: sp.arrive_by,
          confidence: sp.confidence ?? "0.9",
          walk_to_minutes: sp.walk_to_minutes ?? "0",
          walk_from_minutes: sp.walk_from_minutes ?? "0",
        },
        60,
      );
    } catch (e) {
      problem = e instanceof Error ? e.message : String(e);
    }
  }
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Leave-By Planner</h1>
        <p className="text-slate-600">
          When to leave so you arrive on time on most days, from a year of real MBTA subway trips,
          not the timetable.
        </p>
      </div>
      <form className="card space-y-4" method="get">
        <StationPicker stations={stations} origin={sp.origin} destination={sp.destination} />
        <div className="grid gap-3 sm:grid-cols-4">
          <label className="label">
            Arrive by
            <input className="field" type="datetime-local" name="arrive_by" required
              defaultValue={sp.arrive_by ?? defaultArrive()} />
          </label>
          <label className="label">
            Walk to station (min)
            <input className="field" type="number" min={0} max={60} name="walk_to_minutes"
              defaultValue={sp.walk_to_minutes ?? "5"} />
          </label>
          <label className="label">
            Walk from station (min)
            <input className="field" type="number" min={0} max={60} name="walk_from_minutes"
              defaultValue={sp.walk_from_minutes ?? "0"} />
          </label>
          <label className="label">
            On time on
            <select className="field" name="confidence" defaultValue={sp.confidence ?? "0.9"}>
              <option value="0.5">half of days</option>
              <option value="0.8">80% of days</option>
              <option value="0.9">90% of days</option>
              <option value="0.95">95% of days</option>
            </select>
          </label>
        </div>
        <button className="btn" type="submit">Plan</button>
      </form>
      {problem && <div className="card border-amber-300 bg-amber-50 text-sm">{problem}</div>}
      {result && (
        <LeaveByCard r={result} originName={names[result.origin]} destinationName={names[result.destination]} />
      )}
    </div>
  );
}
