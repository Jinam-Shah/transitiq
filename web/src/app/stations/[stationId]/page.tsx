import Link from "next/link";
import { Accessibility } from "lucide-react";
import { ApiProblem } from "@/components/ApiProblem";
import { HourlyChart } from "@/components/HourlyChart";
import { LineDots } from "@/components/LineDots";
import { LivePredictions } from "@/components/LivePredictions";
import { api } from "@/lib/api";
import { hourly } from "@/lib/network";
import { plannerStations } from "@/lib/stations";
import type { AccessAlert, NetworkRoute, StationDetail } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function StationPage({ params }: { params: Promise<{ stationId: string }> }) {
  const { stationId } = await params;
  let s: StationDetail;
  try {
    s = await api<StationDetail>(`v1/stations/${encodeURIComponent(stationId)}`);
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const [stations, access, served] = await Promise.all([
    plannerStations().catch(() => []),
    api<{ data: AccessAlert[] }>("v1/live/accessibility", { station: [stationId] }, 120).then((r) => r.data).catch(() => null),
    api<{ data: NetworkRoute[] }>(`v1/network/stations/${encodeURIComponent(stationId)}/routes`, {}, 3600)
      .then((r) => r.data)
      .catch(() => [] as NetworkRoute[]),
  ]);
  const extra = served.filter((r) => r.kind !== "subway" && r.kind !== "light_rail");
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
          {extra.length > 0 && (
            <div className="mt-3 flex max-w-2xl flex-wrap gap-1.5" aria-label="Also served by">
              {extra.map((r) => (
                <Link
                  key={r.route_id}
                  href={r.kind === "commuter_rail" ? `/map?routes=${r.route_id}` : `/buses/${r.route_id}`}
                  title={r.long_name ?? r.name}
                  className="rounded-md px-1.5 py-0.5 text-xs font-bold no-underline hover:no-underline hover:opacity-90"
                  style={{ background: r.color, color: r.text_color }}
                >
                  {r.kind === "commuter_rail" ? r.name.replace(/ Line$/, "") : r.short_name ?? r.name}
                </Link>
              ))}
            </div>
          )}
        </div>
        <div className="flex gap-2">
          <Link className="btn-secondary" href={`/plan?${new URLSearchParams({ from: s.stop_name })}`}>Plan from here</Link>
          <Link className="btn-secondary" href={`/plan?${new URLSearchParams({ to: s.stop_name })}`}>Plan to here</Link>
        </div>
      </div>
      <section className="card">
        <h2 className="mb-3 font-semibold">Departures</h2>
        <LivePredictions stop={s.station_id} />
      </section>
      <section className="card">
        <h2 className="mb-2 flex items-center gap-2 font-semibold"><Accessibility size={18} /> Elevators and escalators</h2>
        {access === null ? (
          <p className="text-sm text-slate-600">Live status unavailable.</p>
        ) : access.length === 0 ? (
          <p className="text-sm text-emerald-700">All working.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {access.map((a) => (
              <li key={a.alert_id} className="rounded-xl bg-amber-50 p-3 text-amber-950">{a.header}</li>
            ))}
          </ul>
        )}
      </section>
      <section className="card space-y-2">
        <h2 className="font-semibold">Typical wait by hour (weekdays)</h2>
        <HourlyChart points={waits} label="Expected wait by hour, minutes" low={0} high={15} good="low" format={(v) => `${Math.round(v)} min`} />
      </section>
    </div>
  );
}
