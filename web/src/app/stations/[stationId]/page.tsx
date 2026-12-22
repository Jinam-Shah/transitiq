import Link from "next/link";
import { Accessibility, Map } from "lucide-react";
import { ApiProblem } from "@/components/ApiProblem";
import { HourlyChart } from "@/components/HourlyChart";
import { LineDots } from "@/components/LineDots";
import { LivePredictions } from "@/components/LivePredictions";
import { api } from "@/lib/api";
import { hourly } from "@/lib/network";
import { plannerStations } from "@/lib/stations";
import type { AccessAlert, StationDetail } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function StationPage({ params }: { params: Promise<{ stationId: string }> }) {
  const { stationId } = await params;
  let s: StationDetail;
  try {
    s = await api<StationDetail>(`v1/stations/${encodeURIComponent(stationId)}`);
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const [stations, access] = await Promise.all([
    plannerStations().catch(() => []),
    api<{ data: AccessAlert[] }>("v1/live/accessibility", { station: [stationId] }, 120).then((r) => r.data).catch(() => null),
  ]);
  const lines = stations.find((x) => x.id === stationId)?.lines ?? [];
  const waits = hourly(
    s.wait_by_time_bucket.map((b) => ({ time_bucket: b.time_bucket, wait: b.expected_wait_seconds === null ? null : b.expected_wait_seconds / 60 })),
    "wait",
  );
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow"><Link href="/stations">Stations</Link></p>
          <h1 className="mt-1 flex items-center gap-3 text-3xl font-bold tracking-tight">
            {s.stop_name} <LineDots lines={lines} size={12} />
          </h1>
          <p className="text-sm text-slate-500">
            {s.municipality}
            {s.wheelchair_boarding === 1 ? " · step-free access" : ""}
            {!s.in_current_gtfs ? " · no longer in the MBTA schedule" : ""}
          </p>
        </div>
        <div className="flex gap-2">
          <Link className="btn-secondary" href={`/plan?origin=${stationId}`}>Plan from here</Link>
          <Link className="btn-secondary" href={`/plan?destination=${stationId}`}>Plan to here</Link>
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h2 className="mb-2 font-semibold">Next trains</h2>
          <LivePredictions stop={s.station_id} />
        </div>
        <div className="card">
          <h2 className="mb-2 flex items-center gap-2 font-semibold"><Accessibility size={18} /> Elevators and escalators</h2>
          {access === null ? (
            <p className="text-sm text-slate-600">Live status unavailable.</p>
          ) : access.length === 0 ? (
            <p className="text-sm text-emerald-700">All working, as far as the MBTA reports.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {access.map((a) => (
                <li key={a.alert_id} className="rounded-xl bg-amber-50 p-3 text-amber-950">{a.header}</li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-xs text-slate-500">
            <Map size={12} className="inline align-[-1px]" /> <Link href="/map">See trains near this station</Link>
          </p>
        </div>
      </div>
      <section className="card space-y-2">
        <h2 className="font-semibold">How long is the wait, by hour? (weekdays)</h2>
        <p className="text-sm text-slate-600">
          Average minutes from arriving on the platform to the next train, from real train arrivals. Shorter and greener is better.
        </p>
        <HourlyChart points={waits} label="Expected wait by hour, minutes" low={0} high={15} good="low" format={(v) => `${Math.round(v)} min`} />
      </section>
    </div>
  );
}
