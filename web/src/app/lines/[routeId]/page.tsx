import { ApiProblem } from "@/components/ApiProblem";
import { BucketChart } from "@/components/BucketChart";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import type { RouteDetail } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

const DAY_TYPES = ["weekday", "saturday", "sunday", "holiday"];

export default async function LinePage({ params, searchParams }: {
  params: Promise<{ routeId: string }>;
  searchParams: Promise<{ day_type?: string }>;
}) {
  const { routeId } = await params;
  const dayType = DAY_TYPES.includes((await searchParams).day_type ?? "") ? (await searchParams).day_type! : "weekday";
  let r: RouteDetail;
  try {
    r = await api<RouteDetail>(`v1/routes/${encodeURIComponent(routeId)}`, { day_type: dayType });
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const series = (key: "on_time_rate" | "headway_adherence" | "bunching_index") =>
    r.by_time_bucket.map((b) => ({ bucket: b.time_bucket, value: b[key] }));
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">
          <span className="mr-2 inline-block h-4 w-4 rounded-full" style={{ background: r.color ?? "#999" }} />
          {r.route_name}
        </h1>
        <nav className="mt-2 flex gap-3 text-sm">
          {DAY_TYPES.map((d) => (
            <a key={d} href={`?day_type=${d}`} className={d === dayType ? "font-bold" : ""}>{d}</a>
          ))}
        </nav>
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="card"><p className="text-xs text-slate-500">On time (segments)</p><p className="text-2xl font-semibold">{pct(r.overall.on_time_rate)}</p></div>
        <div className="card"><p className="text-xs text-slate-500">Headways within 150% of schedule</p><p className="text-2xl font-semibold">{pct(r.overall.headway_adherence)}</p></div>
        <div className="card"><p className="text-xs text-slate-500">Bunching events</p><p className="text-2xl font-semibold">{r.overall.bunching_events ?? "–"}</p></div>
        <div className="card"><p className="text-xs text-slate-500">Ghost rate</p><p className="text-2xl font-semibold">{pct(r.overall.ghost_rate, 1)}</p></div>
      </div>
      <div className="card space-y-6">
        <BucketChart label="On-time rate by time of day" points={series("on_time_rate")} />
        <BucketChart label="Headway adherence by time of day" points={series("headway_adherence")} />
        <BucketChart label="Bunching index by time of day" points={series("bunching_index")} max={0.2} format={(v) => v.toFixed(3)} />
      </div>
      <p className="text-xs text-slate-500">
        On time: a segment no slower than its scheduled time plus 60 seconds. Bunching: a train
        within 25% of the scheduled headway of the one before. From MBTA LAMP history.
      </p>
    </div>
  );
}
