import { hourLabel } from "@/lib/network";

/**
 * One bar per service hour with a labelled y axis and gridlines. `good` says which way is
 * better, so bars can be coloured from red (bad) to green (good) between `low` and `high`.
 */
export function HourlyChart({
  points,
  label,
  low,
  high,
  good = "high",
  format = (v: number) => `${Math.round(v * 100)}%`,
  marker,
}: {
  points: { hour: number; value: number | null }[];
  label: string;
  low: number;
  high: number;
  good?: "high" | "low";
  format?: (v: number) => string;
  marker?: number;
}) {
  const W = 640;
  const H = 200;
  const pad = { l: 44, r: 8, t: 12, b: 28 };
  const bw = (W - pad.l - pad.r) / points.length;
  const clamp = (v: number) => Math.min(Math.max(v, low), high);
  const y = (v: number) => pad.t + (1 - (clamp(v) - low) / (high - low)) * (H - pad.t - pad.b);
  const ticks = [low, (low + high) / 2, high];
  const color = (v: number) => {
    let t = (clamp(v) - low) / (high - low);
    if (good === "low") t = 1 - t;
    return t > 0.75 ? "#16a34a" : t > 0.5 ? "#84cc16" : t > 0.3 ? "#f59e0b" : "#ef4444";
  };
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={label}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="stroke-slate-200" strokeDasharray="3 3" />
          <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" className="fill-slate-500 text-[11px]">
            {format(t)}
          </text>
        </g>
      ))}
      {marker !== undefined && (
        <line x1={pad.l} x2={W - pad.r} y1={y(marker)} y2={y(marker)} className="stroke-slate-400" strokeWidth={1} />
      )}
      {points.map((p, i) =>
        p.value === null ? null : (
          <rect
            key={p.hour}
            data-testid="bar"
            x={pad.l + i * bw + bw * 0.14}
            y={y(p.value)}
            width={bw * 0.72}
            height={Math.max(H - pad.b - y(p.value), 1)}
            rx={3}
            fill={color(p.value)}
          >
            <title>{`${hourLabel(p.hour)}–${hourLabel(p.hour + 1)}: ${format(p.value)}`}</title>
          </rect>
        ),
      )}
      {points.map((p, i) =>
        p.hour % 3 === 0 ? (
          <text key={`t${p.hour}`} x={pad.l + i * bw + bw / 2} y={H - 9} textAnchor="middle" className="fill-slate-500 text-[11px]">
            {hourLabel(p.hour).replace(" ", "").toLowerCase()}
          </text>
        ) : null,
      )}
    </svg>
  );
}
