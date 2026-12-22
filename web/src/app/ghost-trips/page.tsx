import { ApiProblem } from "@/components/ApiProblem";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import type { GhostRow, GhostSummary } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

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
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-bold">Ghost Trip leaderboard</h1>
      <p className="max-w-3xl text-slate-600">
        A ghost trip is scheduled but never seen with a vehicle. Trips are judged only while our
        real-time collector covered the whole trip and the route reported positions that day;
        canceled trips were announced to riders, so they are counted separately.
      </p>
      <div className="grid gap-3 sm:grid-cols-3">
        {summary.map((s) => (
          <div key={s.mode} className="card">
            <p className="text-xs uppercase text-slate-500">{s.mode.replace("_", " ")}</p>
            <p className="text-2xl font-semibold">{pct(s.ghost_rate, 2)}</p>
            <p className="text-xs text-slate-500">{s.ghost_trips} of {s.judged_trips} judged trips</p>
          </div>
        ))}
      </div>
      <table className="w-full text-sm">
        <thead className="text-left text-slate-500">
          <tr><th className="py-1">Route</th><th>Ghost rate</th><th>Ghosts</th><th>Judged</th><th>Canceled</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.route_id} className="border-t border-slate-100">
              <td className="py-1.5">{r.route_name ?? r.route_id} <span className="text-slate-400">({r.route_id})</span></td>
              <td>{pct(r.ghost_rate, 1)}</td><td>{r.ghost_trips}</td><td>{r.judged_trips}</td><td>{r.canceled_trips}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
