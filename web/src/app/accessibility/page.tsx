import Link from "next/link";
import { Accessibility, MoveVertical } from "lucide-react";
import { api } from "@/lib/api";
import { plannerStations, stationNames } from "@/lib/stations";
import type { AccessAlert, Outage } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata = { title: "Elevators and escalators" };

const EFFECT = {
  ELEVATOR_CLOSURE: "Elevator",
  ESCALATOR_CLOSURE: "Escalator",
  ACCESS_ISSUE: "Access issue",
} as Record<string, string>;

export default async function AccessibilityPage({ searchParams }: { searchParams: Promise<{ type?: string }> }) {
  const type = (await searchParams).type;
  const [live, history, stations] = await Promise.all([
    api<{ data: AccessAlert[] }>("v1/live/accessibility", {}, 120).then((r) => r.data).catch(() => null),
    api<Outage[]>("v1/accessibility/outages", { status: "active", limit: 500 }).catch(() => [] as Outage[]),
    plannerStations().catch(() => []),
  ]);
  const names = stationNames(stations);
  const rows = (live ?? []).filter((a) => !type || (type === "elevator" ? a.effect === "ELEVATOR_CLOSURE" : a.effect === "ESCALATOR_CLOSURE"));
  const stationOf = (a: AccessAlert) => a.stops.find((s) => s.startsWith("place-"));
  const elevators = (live ?? []).filter((a) => a.effect === "ELEVATOR_CLOSURE").length;
  const escalators = (live ?? []).filter((a) => a.effect === "ESCALATOR_CLOSURE").length;
  const longest = [...history].sort((a, b) => a.start_ts.localeCompare(b.start_ts)).slice(0, 8);
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Elevators and escalators</h1>
        <p className="mt-1 text-slate-600">
          What&rsquo;s out of service right now, from live MBTA alerts. Saved trips warn you when one is at a station you use.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Link href="?type=elevator" className="card card-hover no-underline">
          <p className="eyebrow">Elevators out</p>
          <p className="mt-1 text-3xl font-bold text-slate-900">{live ? elevators : "–"}</p>
        </Link>
        <Link href="?type=escalator" className="card card-hover no-underline">
          <p className="eyebrow">Escalators out</p>
          <p className="mt-1 text-3xl font-bold text-slate-900">{live ? escalators : "–"}</p>
        </Link>
        <Link href="?" className="card card-hover no-underline">
          <p className="eyebrow">All access alerts</p>
          <p className="mt-1 text-3xl font-bold text-slate-900">{live ? live.length : "–"}</p>
        </Link>
      </div>
      {live === null && <div className="card text-sm text-amber-900">Live MBTA alerts are unavailable right now.</div>}
      <ul className="grid gap-3 md:grid-cols-2">
        {rows.map((a) => {
          const sid = stationOf(a);
          return (
            <li key={a.alert_id} className="card flex gap-3 p-4">
              <span className="h-fit rounded-xl bg-amber-100 p-2 text-amber-800">
                {a.effect === "ELEVATOR_CLOSURE" ? <MoveVertical size={18} /> : <Accessibility size={18} />}
              </span>
              <div className="text-sm">
                <p className="font-semibold">
                  {sid ? <Link href={`/stations/${sid}`}>{names[sid] ?? sid.replace("place-", "")}</Link> : "MBTA"}{" "}
                  <span className="font-normal text-slate-500">· {EFFECT[a.effect] ?? a.effect}</span>
                </p>
                <p className="text-slate-700">{a.header}</p>
              </div>
            </li>
          );
        })}
      </ul>
      {live && rows.length === 0 && <p className="text-slate-600">Nothing reported out of service.</p>}
      {longest.length > 0 && (
        <section className="card space-y-2">
          <h2 className="font-semibold">Longest-running outages in our records</h2>
          <ul className="divide-y divide-slate-100 text-sm">
            {longest.map((o) => (
              <li key={o.facility_id} className="flex justify-between gap-3 py-2">
                <span>
                  {o.station_id ? <Link href={`/stations/${o.station_id}`}>{o.station_name ?? o.station_id}</Link> : "–"} · {o.facility_name}
                </span>
                <span className="shrink-0 text-slate-500">since {new Date(o.start_ts).toLocaleDateString()}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
