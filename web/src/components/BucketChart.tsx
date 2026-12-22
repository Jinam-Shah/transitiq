/** A value per 15-minute bucket of the day (0-95) as an SVG bar chart; null = no data. */
export function BucketChart({ points, label, max = 1, format = (v: number) => `${Math.round(v * 100)}%` }: {
  points: { bucket: number; value: number | null }[];
  label: string;
  max?: number;
  format?: (v: number) => string;
}) {
  const width = 96 * 6;
  const height = 120;
  return (
    <figure>
      <figcaption className="mb-1 text-sm font-medium text-slate-700">{label}</figcaption>
      <svg viewBox={`0 0 ${width} ${height + 16}`} className="w-full" role="img" aria-label={label}>
        {points.map((p) =>
          p.value === null ? null : (
            <rect
              key={p.bucket}
              data-testid="bar"
              x={p.bucket * 6}
              y={height - (Math.min(p.value, max) / max) * height}
              width={5}
              height={(Math.min(p.value, max) / max) * height}
              className="fill-blue-500"
            >
              <title>{`${String(Math.floor(p.bucket / 4)).padStart(2, "0")}:${String((p.bucket % 4) * 15).padStart(2, "0")} ${format(p.value)}`}</title>
            </rect>
          ),
        )}
        {[0, 6, 12, 18].map((h) => (
          <text key={h} x={h * 24} y={height + 13} className="fill-slate-500 text-[10px]">
            {h}:00
          </text>
        ))}
      </svg>
    </figure>
  );
}
