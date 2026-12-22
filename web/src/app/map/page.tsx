import { MapExplorerClient } from "@/components/LiveMapClient";
import { api } from "@/lib/api";
import type { NetworkRoute } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata = { title: "Live map" };

const LEGACY: Record<string, string[]> = {
  Red: ["Red", "Mattapan"],
  Orange: ["Orange"],
  Blue: ["Blue"],
  Green: ["Green-B", "Green-C", "Green-D", "Green-E"],
  Mattapan: ["Mattapan"],
};
const SUBWAY = ["Red", "Mattapan", "Orange", "Blue", "Green-B", "Green-C", "Green-D", "Green-E"];

export default async function MapPage({ searchParams }: { searchParams: Promise<{ line?: string; routes?: string }> }) {
  const sp = await searchParams;
  const routes = await api<{ data: NetworkRoute[] }>("v1/network/routes", {}, 3600)
    .then((r) => r.data)
    .catch(() => [] as NetworkRoute[]);
  const known = new Set(routes.map((r) => r.route_id));
  const asked = (sp.routes ?? "").split(",").filter((r) => known.has(r)).slice(0, 12);
  const initial = asked.length ? asked : sp.line && LEGACY[sp.line] ? LEGACY[sp.line] : SUBWAY;
  return (
    <div className="space-y-3">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Live map</h1>
        <p className="mt-1 text-slate-600">Every train and bus where it is right now. Tap a station for its next arrivals.</p>
      </div>
      {routes.length ? (
        <MapExplorerClient routes={routes} initial={initial} />
      ) : (
        <div className="card text-sm text-slate-600">The route list is unavailable right now; try again in a minute.</div>
      )}
    </div>
  );
}
