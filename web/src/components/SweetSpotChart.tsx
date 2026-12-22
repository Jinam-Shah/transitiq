import { clockTime } from "@/lib/format";
import type { SweetSpot } from "@/lib/types";

/**
 * "When is it best to go?": the time to allow (leave-by to arrive-by) for each arrival time
 * around yours. Lower bars are quicker, more predictable trips.
 */
export function SweetSpotChart({ data, chosen }: { data: SweetSpot; chosen?: string }) {
  const pts = data.points;
  if (!pts.length) return null;
  const max = Math.max(...pts.map((p) => p.minutes_to_allow));
  const min = Math.min(...pts.map((p) => p.minutes_to_allow));
  const floor = Math.max(0, Math.floor((min - 5) / 5) * 5);
  const top = Math.ceil((max + 2) / 5) * 5;
  const W = 640;
  const H = 180;
  const pad = { l: 34, r: 8, t: 10, b: 26 };
  const bw = (W - pad.l - pad.r) / pts.length;
  const y = (v: number) => pad.t + (1 - (v - floor) / (top - floor)) * (H - pad.t - pad.b);
  const chosenKey = chosen?.slice(11, 16);
  const mine = pts.find((p) => p.arrive_by.slice(11, 16) === chosenKey);
  const best = data.best;
  const ticks = [floor, Math.round((floor + top) / 2), top];
  const every = Math.ceil(pts.length / 8);
  return (
    <figure className="card space-y-3">
      <figcaption>
        <p className="font-semibold">When is it best to go?</p>
        <p className="text-sm text-slate-600">
          Time to allow, door to door, for each arrival time ({Math.round(data.confidence * 100)}% of days on time).{" "}
          {mine && best.minutes_to_allow < mine.minutes_to_allow - 1 ? (
            <>
              Arriving by <b>{clockTime(best.arrive_by)}</b> needs only <b>{best.minutes_to_allow} min</b>,{" "}
              {mine.minutes_to_allow - best.minutes_to_allow} min less than {clockTime(mine.arrive_by)}.
            </>
          ) : (
            <>
              Quickest: arrive by <b>{clockTime(best.arrive_by)}</b> and allow <b>{best.minutes_to_allow} min</b>.
            </>
          )}
        </p>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Minutes to allow by arrival time">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="stroke-slate-200" strokeDasharray="3 3" />
            <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" className="fill-slate-500 text-[11px]">
              {t}
            </text>
          </g>
        ))}
        {pts.map((p, i) => {
          const key = p.arrive_by.slice(11, 16);
          const isMine = key === chosenKey;
          const isBest = p.arrive_by === best.arrive_by;
          return (
            <g key={p.arrive_by}>
              <rect
                x={pad.l + i * bw + bw * 0.15}
                y={y(p.minutes_to_allow)}
                width={bw * 0.7}
                height={H - pad.b - y(p.minutes_to_allow)}
                rx={3}
                className={isMine ? "fill-brand-600" : isBest ? "fill-emerald-500" : "fill-brand-100"}
              >
                <title>{`Arrive by ${clockTime(p.arrive_by)}: leave by ${clockTime(p.leave_by)} (allow ${p.minutes_to_allow} min; typical ${p.typical_minutes}, bad day ${p.bad_day_minutes})`}</title>
              </rect>
              {i % every === 0 && (
                <text x={pad.l + i * bw + bw / 2} y={H - 8} textAnchor="middle" className="fill-slate-500 text-[11px]">
                  {clockTime(p.arrive_by).replace(":00", "").replace(" AM", "a").replace(" PM", "p")}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <p className="flex gap-4 text-xs text-slate-500">
        <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-sm bg-brand-600" />your time</span>
        <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-sm bg-emerald-500" />quickest</span>
        <span>minutes to allow, by arrival time</span>
      </p>
    </figure>
  );
}
