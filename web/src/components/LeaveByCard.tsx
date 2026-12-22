import type { LeaveBy } from "@/lib/types";
import { clockTime } from "@/lib/format";

/** The planner's answer: when to leave, the spread, and the timetable's answer for comparison. */
export function LeaveByCard({ r, originName, destinationName }: {
  r: LeaveBy;
  originName?: string;
  destinationName?: string;
}) {
  const q = r.journey_minutes;
  const buffer = r.schedule.extra_buffer_minutes;
  return (
    <div className="card space-y-4" data-testid="leave-by">
      <div>
        <p className="text-sm text-slate-500">
          {r.line} Line · {originName ?? r.origin} → {destinationName ?? r.destination}
        </p>
        <p className="mt-1 text-3xl font-bold">Leave by {clockTime(r.leave_by)}</p>
        <p className="text-slate-700">
          to arrive by {clockTime(r.arrive_by)} on {Math.round(r.confidence * 100)}% of days like
          this one.
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <Stat label="Typical trip" value={`${r.door_to_door_minutes.typical} min`} />
        <Stat label="Bad days" value={`${r.door_to_door_minutes.bad_day} min`} />
        <Stat label="On the platform by" value={clockTime(r.be_on_platform_by)} />
        <Stat
          label="Schedule says leave"
          value={r.schedule.leave_by ? clockTime(r.schedule.leave_by) : "–"}
        />
      </div>
      {buffer !== null && (
        <p className="text-sm text-slate-700">
          {buffer > 0.5
            ? `Leave ${Math.round(buffer)} min earlier than the timetable suggests.`
            : buffer < -0.5
              ? `The timetable is over-cautious here: you can leave ${Math.round(-buffer)} min later.`
              : "The timetable is about right for this trip."}
        </p>
      )}
      <Spread q={q} />
      <p className="text-xs text-slate-500">
        Waiting + riding, platform to platform: half of trips take under {q.p50} min, 9 in 10
        under {q.p90} min. Weather: {r.conditions.weather}; alerts:{" "}
        {typeof r.conditions.alerts === "string"
          ? r.conditions.alerts
          : `${r.conditions.alerts.delay_alerts} delay, ${r.conditions.alerts.disruption_alerts} disruption`}
        ; recent delays: {r.conditions.recent_delays}. Model {r.model_run}.
      </p>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-slate-50 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="text-lg font-semibold">{value}</p>
    </div>
  );
}

/** p50..p95 as a bar so "the spread" is visible; labels sit below so close values never overlap. */
export function Spread({ q }: { q: LeaveBy["journey_minutes"] }) {
  const max = Math.max(q.p95 * 1.1, 1);
  const marks = [
    ["50%", q.p50],
    ["80%", q.p80],
    ["90%", q.p90],
    ["95%", q.p95],
  ] as const;
  return (
    <div aria-label="journey time spread">
      <div className="relative h-4 rounded bg-slate-100">
        <div
          className="absolute inset-y-0 rounded bg-blue-200"
          style={{ left: `${(q.p50 / max) * 100}%`, width: `${((q.p95 - q.p50) / max) * 100}%` }}
        />
        {marks.map(([label, v]) => (
          <div
            key={label}
            className="absolute inset-y-0 border-l-2 border-blue-700"
            style={{ left: `${(v / max) * 100}%` }}
          />
        ))}
      </div>
      <dl className="mt-1 grid grid-cols-4 text-xs text-slate-600">
        {marks.map(([label, v]) => (
          <div key={label}>
            <dt className="inline">{label} of trips under </dt>
            <dd className="inline font-semibold text-slate-900">{v} min</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
