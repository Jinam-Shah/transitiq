import { ApiProblem } from "@/components/ApiProblem";
import { api } from "@/lib/api";
import type { Outage } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

export default async function AccessibilityPage({ searchParams }: { searchParams: Promise<{ type?: string }> }) {
  const type = (await searchParams).type;
  let rows: Outage[];
  try {
    rows = await api<Outage[]>("v1/accessibility/outages", {
      status: "active",
      limit: 500,
      facility_type: type === "elevator" || type === "escalator" ? type : undefined,
    });
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Accessibility Watch</h1>
      <p className="text-slate-600">Elevators and escalators reported out of service, from MBTA alerts.</p>
      <nav className="flex gap-3 text-sm">
        <a href="?">all</a><a href="?type=elevator">elevators</a><a href="?type=escalator">escalators</a>
      </nav>
      <table className="w-full text-sm">
        <thead className="text-left text-slate-500">
          <tr><th className="py-1">Station</th><th>Facility</th><th>Type</th><th>Out since</th></tr>
        </thead>
        <tbody>
          {rows.map((o) => (
            <tr key={o.facility_id} className="border-t border-slate-100">
              <td className="py-1.5">{o.station_id ? <a href={`/stations/${o.station_id}`}>{o.station_name ?? o.station_id}</a> : "–"}</td>
              <td>{o.facility_name}</td>
              <td>{o.facility_type}</td>
              <td>{new Date(o.start_ts).toLocaleDateString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length === 0 && <p className="text-slate-600">No outages reported in the latest data.</p>}
    </div>
  );
}
