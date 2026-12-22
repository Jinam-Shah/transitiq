import Link from "next/link";
import { api } from "@/lib/api";

export const dynamic = "force-dynamic";

type Station = { station_id: string; stop_name: string; municipality: string | null };

export default async function StationsPage({ searchParams }: { searchParams: Promise<{ q?: string }> }) {
  const q = ((await searchParams).q ?? "").trim();
  const rows = q.length >= 2 ? await api<Station[]>("v1/stations", { q, limit: 30 }).catch(() => []) : [];
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Stations</h1>
      <form method="get" className="flex gap-2">
        <input className="field max-w-md" name="q" defaultValue={q} placeholder="Park Street, Harvard…" minLength={2} />
        <button className="btn" type="submit">Search</button>
      </form>
      <ul className="space-y-1">
        {rows.map((s) => (
          <li key={s.station_id}>
            <Link href={`/stations/${s.station_id}`}>{s.stop_name}</Link>{" "}
            <span className="text-sm text-slate-500">{s.municipality}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
