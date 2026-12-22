import Link from "next/link";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import type { GhostSummary, Outage } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

export default async function Home() {
  const [ghosts, outages] = await Promise.all([
    api<GhostSummary[]>("v1/ghost-trips/summary").catch(() => [] as GhostSummary[]),
    api<Outage[]>("v1/accessibility/outages", { status: "active", limit: 500 }).catch(() => [] as Outage[]),
  ]);
  const bus = ghosts.find((g) => g.mode === "bus");
  return (
    <div className="space-y-8">
      <section className="space-y-3">
        <h1 className="text-3xl font-bold">Boston transit, measured, not scheduled.</h1>
        <p className="max-w-2xl text-slate-700">
          TransitIQ learns from a year of real MBTA trips to tell you when to leave, which buses
          never show up, where trains bunch, and which elevators are out right now.
        </p>
        <Link href="/plan" className="btn no-underline">Plan a trip</Link>
      </section>
      <section className="grid gap-4 sm:grid-cols-3">
        <Link href="/plan" className="card no-underline hover:border-blue-400">
          <p className="font-semibold text-slate-900">Leave-By Planner</p>
          <p className="text-sm text-slate-600">&ldquo;Leave by 8:12 to arrive by 9:00 on 90% of days.&rdquo;</p>
        </Link>
        <Link href="/ghost-trips" className="card no-underline hover:border-blue-400">
          <p className="font-semibold text-slate-900">Ghost trips</p>
          <p className="text-sm text-slate-600">
            {bus ? `${pct(bus.ghost_rate, 1)} of judged bus trips never ran (${bus.first_day} to ${bus.last_day}).` : "Scheduled trips that never ran."}
          </p>
        </Link>
        <Link href="/accessibility" className="card no-underline hover:border-blue-400">
          <p className="font-semibold text-slate-900">Accessibility Watch</p>
          <p className="text-sm text-slate-600">
            {outages.length ? `${outages.length} elevators and escalators out right now.` : "Elevator and escalator outages."}
          </p>
        </Link>
      </section>
    </div>
  );
}
