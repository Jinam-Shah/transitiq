import Link from "next/link";
import { AlertTriangle, CheckCircle2, Clock, Info } from "lucide-react";
import { RouteChip } from "@/components/LineDots";
import { ROUTE_BY_ID } from "@/lib/network";
import type { LineStatus } from "@/lib/types";

const LOOK = {
  normal: { text: "Good service", icon: CheckCircle2, cls: "text-emerald-700" },
  notice: { text: "Service notice", icon: Info, cls: "text-sky-700" },
  delays: { text: "Delays", icon: Clock, cls: "text-amber-700" },
  major: { text: "Major disruption", icon: AlertTriangle, cls: "text-red-700" },
} as const;

/** How every subway line is running right now, from MBTA alerts; tap a line for details. */
export function LineStatusBoard({ rows, updated }: { rows: LineStatus[]; updated?: string }) {
  const problems = rows.filter((r) => r.status === "delays" || r.status === "major").length;
  return (
    <section className="card p-0">
      <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
        <div>
          <h2 className="font-semibold">Subway right now</h2>
          <p className="text-xs text-slate-500">
            {problems === 0 ? "No delays reported" : `${problems} ${problems === 1 ? "line" : "lines"} with delays or disruptions`}
            {updated ? ` · ${updated}` : ""}
          </p>
        </div>
        <Link href="/map" className="text-sm">Live map</Link>
      </div>
      <ul className="divide-y divide-slate-100">
        {rows.map((r) => {
          const info = ROUTE_BY_ID[r.route_id];
          const look = LOOK[r.status];
          const Icon = look.icon;
          const body = (
            <span className="flex w-full items-center gap-3">
              <RouteChip label={info?.short ?? r.route_id} color={info?.color ?? "#64748b"} />
              <span className="flex-1 font-medium">{info?.name ?? r.route_id}</span>
              <span className={`flex items-center gap-1 text-sm font-medium ${look.cls}`}>
                <Icon size={16} /> {look.text}
              </span>
            </span>
          );
          return (
            <li key={r.route_id}>
              {r.headlines.length ? (
                <details className="group px-5 py-2.5">
                  <summary className="flex cursor-pointer list-none items-center">{body}</summary>
                  <ul className="mt-2 space-y-1.5 pl-11 text-sm text-slate-600">
                    {r.headlines.map((h) => (
                      <li key={h}>{h}</li>
                    ))}
                  </ul>
                </details>
              ) : (
                <div className="px-5 py-2.5">{body}</div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
