import { ApiProblem } from "@/components/ApiProblem";
import { BucketChart } from "@/components/BucketChart";
import { LivePredictions } from "@/components/LivePredictions";
import { api } from "@/lib/api";
import type { StationDetail } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

export default async function StationPage({ params }: { params: Promise<{ stationId: string }> }) {
  const { stationId } = await params;
  let s: StationDetail;
  try {
    s = await api<StationDetail>(`v1/stations/${encodeURIComponent(stationId)}`);
  } catch (e) {
    return <ApiProblem error={e} />;
  }
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">{s.stop_name}</h1>
        <p className="text-sm text-slate-500">
          {s.municipality}
          {s.wheelchair_boarding === 1 ? " · accessible" : ""}
          {!s.in_current_gtfs ? " · no longer in the MBTA schedule" : ""}
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h2 className="mb-2 font-semibold">Next trains</h2>
          <LivePredictions stop={s.station_id} />
        </div>
        <div className="card">
          <h2 className="mb-2 font-semibold">Elevators and escalators out now</h2>
          {s.outages_now.length === 0 ? (
            <p className="text-sm text-slate-600">None reported.</p>
          ) : (
            <ul className="text-sm">
              {s.outages_now.map((o) => (
                <li key={o.facility_id}>{o.facility_name} (since {new Date(o.start_ts).toLocaleDateString()})</li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <div className="card">
        <BucketChart
          label="Expected wait for the next train, weekdays (minutes)"
          points={s.wait_by_time_bucket.map((b) => ({ bucket: b.time_bucket, value: b.expected_wait_seconds === null ? null : b.expected_wait_seconds / 60 }))}
          max={15}
          format={(v) => `${v.toFixed(1)} min`}
        />
      </div>
    </div>
  );
}
