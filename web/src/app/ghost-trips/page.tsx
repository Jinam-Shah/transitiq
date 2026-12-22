import { Ghost } from "lucide-react";
import { ApiProblem } from "@/components/ApiProblem";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import type { GhostRow, GhostSummary } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata = { title: "Ghost trips" };

export default async function GhostTripsPage() {
  let rows: GhostRow[];
  let summary: GhostSummary[];
  try {
    [rows, summary] = await Promise.all([
      api<GhostRow[]>("v1/ghost-trips/leaderboard", { min_judged: 10, limit: 25 }),
      api<GhostSummary[]>("v1/ghost-trips/summary"),
    ]);
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const worst = rows[0];
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Ghost trips</h1>
        <p className="mt-1 text-slate-600">The bus on the schedule that never came.</p>
      </div>
      <section className="card grid gap-5 md:grid-cols-[auto_1fr]">
        <span className="grid h-16 w-16 place-items-center rounded-2xl bg-brand-50 text-brand-600"><Ghost size={34} /></span>
        <div className="space-y-2 text-[15px] leading-relaxed text-slate-700">
          <p>
            <b>A ghost trip is a scheduled trip that never ran.</b> The timetable promised it, the MBTA never announced a
            cancellation, and no vehicle ever showed up. If you have stood at a stop watching the countdown say &ldquo;2 min&rdquo;
            and then vanish, you have met one.
          </p>
          <p>
            <b>How we count them.</b> Our collector records where every MBTA vehicle is, around the clock. We judge a trip
            only when we were recording for its whole scheduled time and the route was reporting vehicle positions that day,
            so outages on our side or the MBTA&rsquo;s are not counted as ghosts. Trips the MBTA cancelled in advance are counted
            separately: riders were told.
          </p>
          <p className="text-sm text-slate-500">
            Why it matters: a ghost doubles your wait, and the timetable and most apps still show it. Routes with many ghosts
            need a bigger buffer; the planner&rsquo;s reliability data reflects this for the subway.
          </p>
        </div>
      </section>
      <div className="grid gap-3 sm:grid-cols-3">
        {summary.map((s) => (
          <div key={s.mode} className="card">
            <p className="eyebrow">{s.mode.replace("_", " ")}</p>
            <p className="mt-1 text-3xl font-bold">{pct(s.ghost_rate, 2)}</p>
            <p className="text-sm text-slate-500">
              {s.ghost_trips.toLocaleString()} ghosts in {s.judged_trips.toLocaleString()} judged trips · {s.first_day} to {s.last_day}
            </p>
          </div>
        ))}
      </div>
      <section className="card overflow-x-auto p-0">
        <div className="px-5 pt-4">
          <h2 className="font-semibold">Routes with the most ghosts</h2>
          <p className="text-sm text-slate-500">
            {worst ? `On ${worst.route_name ?? worst.route_id}, about 1 in ${Math.max(1, Math.round(1 / (worst.ghost_rate || 1)))} judged trips never ran.` : ""}{" "}
            Routes with at least 10 judged trips.
          </p>
        </div>
        <table className="mt-2 w-full text-sm">
          <thead className="text-left text-slate-500">
            <tr className="border-b border-slate-100">
              <th className="px-5 py-2 font-medium">Route</th>
              <th className="py-2 font-medium">Ghost rate</th>
              <th className="py-2 font-medium">Ghosts</th>
              <th className="py-2 font-medium">Judged</th>
              <th className="py-2 pr-5 font-medium">Cancelled (announced)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.route_id} className="border-t border-slate-100">
                <td className="px-5 py-2">
                  <span className="font-medium">{r.route_name ?? r.route_id}</span>{" "}
                  <span className="text-slate-400">{r.route_id}</span>
                </td>
                <td className="py-2">
                  <span className="flex items-center gap-2">
                    <span className="h-1.5 w-16 overflow-hidden rounded bg-slate-100">
                      <span className="block h-full bg-red-500" style={{ width: `${Math.min(100, (r.ghost_rate ?? 0) * 500)}%` }} />
                    </span>
                    {pct(r.ghost_rate, 1)}
                  </span>
                </td>
                <td className="py-2">{r.ghost_trips}</td>
                <td className="py-2">{r.judged_trips}</td>
                <td className="py-2 pr-5">{r.canceled_trips}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="px-5 pb-4 text-sm text-slate-500">Not enough judged trips yet.</p>}
      </section>
    </div>
  );
}
