import Link from "next/link";
import { ApiProblem } from "@/components/ApiProblem";
import { api } from "@/lib/api";
import type { Route } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

export default async function LinesPage() {
  let routes: Route[];
  try {
    routes = [
      ...(await api<Route[]>("v1/routes", { mode: "subway" })),
      ...(await api<Route[]>("v1/routes", { mode: "light_rail" })),
    ];
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Lines</h1>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {routes.map((r) => (
          <Link key={r.route_id} href={`/lines/${r.route_id}`} className="card no-underline">
            <span className="mr-2 inline-block h-3 w-3 rounded-full" style={{ background: r.color ?? "#999" }} />
            <span className="font-semibold text-slate-900">{r.route_name}</span>
          </Link>
        ))}
      </div>
    </div>
  );
}
