import { BusRouteList } from "@/components/BusRouteList";
import { api } from "@/lib/api";
import type { NetworkRoute } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata = { title: "Buses" };

export default async function BusesPage() {
  const routes = await api<{ data: NetworkRoute[] }>("v1/network/routes", { kind: ["bus", "silver_line"] }, 3600)
    .then((r) => r.data)
    .catch(() => null);
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold tracking-tight">Buses</h1>
      {routes ? <BusRouteList routes={routes} /> : <div className="card text-sm text-slate-600">The route list is unavailable right now.</div>}
    </div>
  );
}
