import { LINE_COLOR } from "@/lib/network";

/** Small coloured dots for the lines at a station. */
export function LineDots({ lines, size = 10 }: { lines: string[]; size?: number }) {
  return (
    <span className="inline-flex items-center gap-1" aria-label={lines.join(", ") + " Line"}>
      {lines.map((l) => (
        <span
          key={l}
          title={`${l} Line`}
          className="inline-block rounded-full ring-2 ring-white"
          style={{ width: size, height: size, background: LINE_COLOR[l] ?? "#94a3b8" }}
        />
      ))}
    </span>
  );
}

/** A route chip: "E" on Green, "RL" on Red, a bus number on yellow... */
export function RouteChip({ label, color, text = "#fff", title }: { label: string; color: string; text?: string; title?: string }) {
  return (
    <span
      title={title}
      className="inline-flex h-6 min-w-6 items-center justify-center rounded-md px-1.5 text-xs font-bold"
      style={{ background: color, color: text }}
    >
      {label}
    </span>
  );
}
