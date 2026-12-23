import Link from "next/link";
import { ApiProblem } from "@/components/ApiProblem";
import { HourlyChart } from "@/components/HourlyChart";
import { RouteChip } from "@/components/LineDots";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import { ROUTE_BY_ID, SUBWAY, bestWorst, grade, hourLabel, hourly } from "@/lib/network";
import type { LineStatus, RouteDetail, RouteNetwork } from "@/lib/types";

export const dynamic = "force-dynamic";

const DAY_TYPES = [
  ["weekday", "Weekdays"],
  ["saturday", "Saturdays"],
  ["sunday", "Sundays"],
] as const;

export async function generateMetadata({ params }: { params: Promise<{ routeId: string }> }) {
  const { routeId } = await params;
  return { title: ROUTE_BY_ID[routeId]?.name ?? routeId };
}

export default async function LinePage({ params, searchParams }: {
  params: Promise<{ routeId: string }>;
  searchParams: Promise<{ day_type?: string }>;
}) {
  const { routeId } = await params;
  const asked = (await searchParams).day_type ?? "weekday";
  const dayType = DAY_TYPES.some(([d]) => d === asked) ? asked : "weekday";
  let r: RouteDetail;
  try {
    r = await api<RouteDetail>(`v1/routes/${encodeURIComponent(routeId)}`, { day_type: dayType });
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const [net, status] = await Promise.all([
    api<{ data: RouteNetwork }>(`v1/network/routes/${encodeURIComponent(routeId)}`, {}, 3600).then((x) => x.data).catch(() => null),
    api<{ data: LineStatus[] }>("v1/live/status", {}, 60).then((x) => x.data.find((s) => s.route_id === routeId) ?? null).catch(() => null),
  ]);
  const info = ROUTE_BY_ID[routeId];
  const g = grade(r.overall.headway_adherence);
  const regular = hourly(r.by_time_bucket, "headway_adherence");
  const bunching = hourly(r.by_time_bucket, "bunching_index");
  const bw = bestWorst(regular.filter((p) => p.hour >= 6 && p.hour <= 22));
  const dayWord = DAY_TYPES.find(([d]) => d === dayType)![1].toLowerCase();
  const stationNames = new Map(net?.stations.map((s) => [s.station_id, s.name]) ?? []);
  const branches = (net?.patterns ?? []).filter((p) => p.direction_id === 0);
  const siblings = info?.line === "Green" ? SUBWAY.filter((s) => s.line === "Green") : [];
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="eyebrow"><Link href="/lines">Lines</Link></p>
          <h1 className="mt-1 flex items-center gap-3 text-3xl font-bold tracking-tight">
            <RouteChip label={info?.short ?? routeId} color={r.color ?? info?.color ?? "#64748b"} />
            {r.route_name}
          </h1>
          {siblings.length > 0 && (
            <nav className="mt-3 flex gap-2">
              {siblings.map((s) => (
                <Link key={s.id} href={`/lines/${s.id}?day_type=${dayType}`} className={`chip ${s.id === routeId ? "chip-active" : ""}`}>
                  {s.short} branch
                </Link>
              ))}
            </nav>
          )}
        </div>
        <nav className="seg">
          {DAY_TYPES.map(([d, label]) => (
            <Link key={d} href={`?day_type=${d}`} className={`rounded-lg px-3 py-1.5 font-medium no-underline hover:no-underline ${d === dayType ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"}`}>
              {label}
            </Link>
          ))}
        </nav>
      </div>

      {status && status.status !== "normal" && (
        <div className={`card text-sm ${status.status === "major" ? "border-red-300 bg-red-50" : status.status === "delays" ? "border-amber-300 bg-amber-50" : "border-sky-200 bg-sky-50"}`}>
          <p className="font-semibold">Right now</p>
          <ul className="mt-1 list-disc pl-5">{status.headlines.map((h) => <li key={h}>{h}</li>)}</ul>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-[auto_1fr]">
        {g && (
          <div className="card flex items-center gap-4 md:flex-col md:justify-center md:px-8 md:text-center">
            <span className="grid h-20 w-20 place-items-center rounded-3xl text-5xl font-bold text-white" style={{ background: g.color }}>{g.letter}</span>
            <div>
              <p className="text-lg font-semibold">{g.words}</p>
              <p className="text-sm text-slate-500">on {dayWord}</p>
            </div>
          </div>
        )}
        <div className="card space-y-2 text-[15px] leading-relaxed text-slate-700">
          <p>
            On {dayWord}, <b>{pct(r.overall.headway_adherence)}</b> of trains came on time (within 1.5× the scheduled gap).
          </p>
          {bw && (
            <p>
              Best around <b>{hourLabel(bw.best.hour)}</b> ({pct(bw.best.value)}), worst around{" "}
              <b>{hourLabel(bw.worst.hour)}</b> ({pct(bw.worst.value)}).
            </p>
          )}

        </div>
      </div>

      <section className="card space-y-2">
        <h2 className="font-semibold">Trains on time, by hour</h2>
        <HourlyChart points={regular} label="Share of trains on their scheduled gap, by hour" low={0.6} high={1} marker={0.8} />
      </section>

      <section className="card space-y-2">
        <h2 className="font-semibold">Trains bunched together, by hour</h2>
        <HourlyChart points={bunching} label="Share of trains bunched, by hour" low={0} high={0.2} good="low" format={(v) => `${Math.round(v * 100)}%`} />
      </section>

      {branches.length > 0 && (
        <section className="card space-y-3">
          <h2 className="font-semibold">Stations</h2>
          {branches.map((p) => (
            <div key={p.pattern_id}>
              {branches.length > 1 && <p className="mb-2 text-sm font-medium text-slate-600">{p.name}</p>}
              <ol className="flex flex-wrap gap-x-1 gap-y-2 text-sm">
                {p.stops.map((sid, i) => (
                  <li key={sid} className="flex items-center gap-1">
                    <Link href={`/stations/${sid}`} className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-800 no-underline hover:bg-slate-200">
                      {stationNames.get(sid) ?? sid}
                    </Link>
                    {i < p.stops.length - 1 && <span className="text-slate-300">→</span>}
                  </li>
                ))}
              </ol>
            </div>
          ))}
          <p className="text-xs text-slate-500">
            <Link href={`/map?routes=${routeId}`}>See {r.route_name} on the live map</Link>
          </p>
        </section>
      )}
    </div>
  );
}
