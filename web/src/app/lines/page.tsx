import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { RouteChip } from "@/components/LineDots";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import { SUBWAY, bestWorst, grade, hourLabel, hourly } from "@/lib/network";
import type { LineStatus, RouteDetail } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata = { title: "Line report cards" };

const STATUS_TEXT = { normal: "Good service now", notice: "Service notice", delays: "Delays now", major: "Disrupted now" } as const;
const STATUS_CLS = { normal: "text-emerald-700", notice: "text-sky-700", delays: "text-amber-700", major: "text-red-700" } as const;

export default async function LinesPage() {
  const [details, status] = await Promise.all([
    Promise.all(SUBWAY.map((r) => api<RouteDetail>(`v1/routes/${r.id}`, { day_type: "weekday" }).catch(() => null))),
    api<{ data: LineStatus[] }>("v1/live/status", {}, 60).then((r) => r.data).catch(() => [] as LineStatus[]),
  ]);
  const live = Object.fromEntries(status.map((s) => [s.route_id, s]));
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Line report cards</h1>
        <p className="mt-1 max-w-2xl text-slate-600">
          Does the next train come when it should? Each grade is the share of weekday trains that arrived within 1.5 times
          the scheduled gap after the one before, from MBTA trip records. Below 80%, expect bunched trains and long waits.
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {SUBWAY.map((r, i) => {
          const d = details[i];
          const g = grade(d?.overall.headway_adherence);
          const bw = d ? bestWorst(hourly(d.by_time_bucket, "headway_adherence", 6, 22)) : null;
          const s = live[r.id];
          return (
            <Link key={r.id} href={`/lines/${r.id}`} className="card card-hover flex flex-col gap-3 no-underline">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-2">
                  <RouteChip label={r.short} color={r.color} />
                  <span className="font-semibold text-slate-900">{r.name}</span>
                </span>
                <ArrowRight size={16} className="text-slate-400" />
              </div>
              {g ? (
                <div className="flex items-center gap-3">
                  <span className="grid h-14 w-14 place-items-center rounded-2xl text-3xl font-bold text-white" style={{ background: g.color }}>
                    {g.letter}
                  </span>
                  <span>
                    <span className="block font-semibold text-slate-900">{g.words}</span>
                    <span className="block text-sm text-slate-600">{pct(d!.overall.headway_adherence)} of trains on their gap</span>
                  </span>
                </div>
              ) : (
                <p className="text-sm text-slate-500">No history yet.</p>
              )}
              {bw && (
                <p className="text-xs text-slate-500">
                  Best around {hourLabel(bw.best.hour)}, worst around {hourLabel(bw.worst.hour)}
                </p>
              )}
              {s && <p className={`mt-auto text-xs font-medium ${STATUS_CLS[s.status]}`}>{STATUS_TEXT[s.status]}</p>}
            </Link>
          );
        })}
      </div>
    </div>
  );
}
