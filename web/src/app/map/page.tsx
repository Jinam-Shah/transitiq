import { LiveMapClient } from "@/components/LiveMapClient";
import { LINE_COLORS, LINES } from "@/lib/format";

export default async function MapPage({ searchParams }: { searchParams: Promise<{ line?: string }> }) {
  const requested = (await searchParams).line ?? "Red";
  const line = (LINES as readonly string[]).includes(requested) ? requested : "Red";
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Live map</h1>
      <nav className="flex gap-3 text-sm">
        {LINES.map((l) => (
          <a key={l} href={`?line=${l}`} className={l === line ? "font-bold" : ""}>{l}</a>
        ))}
      </nav>
      <LiveMapClient line={line} color={LINE_COLORS[line]} />
    </div>
  );
}
