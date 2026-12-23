import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { BusStops } from "@/components/BusStops";
import { MapExplorerClient } from "@/components/LiveMapClient";
import { api } from "@/lib/api";
import type { NetworkRoute, RouteNetwork } from "@/lib/types";

export const dynamic = "force-dynamic";

type Alert = { alert_id: string; effect: string; header: string };

export async function generateMetadata({ params }: { params: Promise<{ routeId: string }> }) {
  const { routeId } = await params;
  return { title: `Bus ${routeId}` };
}

export default async function BusRoutePage({ params }: { params: Promise<{ routeId: string }> }) {
  const { routeId } = await params;
  const [routes, net, alerts] = await Promise.all([
    api<{ data: NetworkRoute[] }>("v1/network/routes", {}, 3600).then((r) => r.data).catch(() => [] as NetworkRoute[]),
    api<{ data: RouteNetwork }>(`v1/network/routes/${encodeURIComponent(routeId)}`, {}, 3600).then((r) => r.data).catch(() => null),
    api<{ data: Alert[] }>("v1/live/alerts", { route: [routeId] }, 60).then((r) => r.data).catch(() => [] as Alert[]),
  ]);
  const route = routes.find((r) => r.route_id === routeId);
  if (!route || !net) {
    return <div className="card text-sm text-slate-600">No such route, or the MBTA did not answer. <Link href="/buses">All buses</Link></div>;
  }
  const names = new Map(net.stations.map((s) => [s.station_id, s.name]));
  // the longest typical pattern in each direction
  const directions = [0, 1]
    .map((dir) => {
      const pats = net.patterns.filter((p) => p.direction_id === dir).sort((a, b) => b.stops.length - a.stops.length);
      const p = pats[0];
      if (!p) return null;
      return {
        heading: `To ${route.directions[dir] ?? p.headsign}`,
        stops: p.stops.map((id) => ({ id, name: names.get(id) ?? id })),
      };
    })
    .filter(Boolean) as { heading: string; stops: { id: string; name: string }[] }[];
  const serviceAlerts = alerts.filter((a) => a.effect !== "ELEVATOR_CLOSURE" && a.effect !== "ESCALATOR_CLOSURE");
  return (
    <div className="space-y-6">
      <div>
        <p className="eyebrow"><Link href="/buses">Buses</Link></p>
        <h1 className="mt-1 flex flex-wrap items-center gap-3 text-3xl font-bold tracking-tight">
          <span className="inline-flex h-10 min-w-14 items-center justify-center rounded-lg px-2 text-xl font-bold" style={{ background: route.color, color: route.text_color }}>
            {route.short_name ?? route.name}
          </span>
          {route.long_name ?? route.name}
        </h1>
      </div>
      {serviceAlerts.length > 0 && (
        <div className="card border-amber-300 bg-amber-50 text-sm text-amber-950">
          <p className="flex items-center gap-2 font-semibold"><AlertTriangle size={16} /> Alerts</p>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            {serviceAlerts.slice(0, 5).map((a) => <li key={a.alert_id}>{a.header}</li>)}
          </ul>
        </div>
      )}
      <MapExplorerClient routes={routes} initial={[routeId]} toolbar={false} height="h-[360px] md:h-[420px]" />
      <section className="card">
        <h2 className="mb-3 font-semibold">Stops</h2>
        <BusStops route={routeId} directions={directions} color={route.color} />
      </section>
    </div>
  );
}
