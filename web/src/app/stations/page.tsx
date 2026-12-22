import Link from "next/link";
import { ApiProblem } from "@/components/ApiProblem";
import { LineDots } from "@/components/LineDots";
import { StationJump } from "@/components/StationJump";
import type { Station } from "@/lib/network";
import { plannerStations } from "@/lib/stations";

export const dynamic = "force-dynamic";
export const metadata = { title: "Stations" };

export default async function StationsPage() {
  let stations: Station[];
  try {
    stations = await plannerStations();
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  const byLetter = new Map<string, Station[]>();
  for (const s of stations) {
    const k = s.name[0].toUpperCase();
    byLetter.set(k, [...(byLetter.get(k) ?? []), s]);
  }
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Stations</h1>
        <p className="mt-1 text-slate-600">Live arrivals, typical waits by hour, and elevator status for every subway station.</p>
      </div>
      <div className="card max-w-xl">
        <StationJump stations={stations} />
      </div>
      <div className="card columns-1 gap-8 sm:columns-2 lg:columns-3">
        {[...byLetter.entries()].map(([letter, list]) => (
          <div key={letter} className="mb-4 break-inside-avoid">
            <p className="eyebrow mb-1">{letter}</p>
            <ul className="space-y-1">
              {list.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-2 text-sm">
                  <Link href={`/stations/${s.id}`}>{s.name}</Link>
                  <LineDots lines={s.lines} size={8} />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
