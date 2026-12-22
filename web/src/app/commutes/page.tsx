import { redirect } from "next/navigation";
import { LeaveByCard } from "@/components/LeaveByCard";
import { StationPicker } from "@/components/StationPicker";
import { api } from "@/lib/api";
import { currentUserId } from "@/lib/auth";
import { listCommutes } from "@/lib/commutes";
import { dayNames, nextArriveBy } from "@/lib/format";
import type { LeaveBy, PlannerStation } from "@/lib/types";
import { removeAllCommutes, removeCommute, saveCommute } from "./actions";

export const dynamic = "force-dynamic";

const ERRORS: Record<string, string> = {
  invalid: "Please fill in every field (and pick at least one day).",
  "same-station": "Origin and destination must be different stations.",
};

export default async function CommutesPage({ searchParams }: {
  searchParams: Promise<Record<string, string | undefined>>;
}) {
  const uid = await currentUserId();
  if (!uid) redirect("/api/auth/signin?callbackUrl=/commutes");
  const sp = await searchParams;
  const [commutes, stations] = await Promise.all([
    listCommutes(uid),
    api<PlannerStation[]>("v1/planner/stations", {}, 3600).catch(() => [] as PlannerStation[]),
  ]);
  const names = Object.fromEntries(stations.map((s) => [s.station_id, s.name ?? s.station_id]));
  const plans = await Promise.all(
    commutes.map(async (c) => {
      const when = nextArriveBy(c.arrive_by, c.days);
      if (!when) return { c, when, plan: null as LeaveBy | null, error: "no upcoming day" };
      try {
        const plan = await api<LeaveBy>(
          "v1/planner/leave-by",
          {
            origin: c.origin,
            destination: c.destination,
            arrive_by: when,
            confidence: c.confidence,
            walk_to_minutes: c.walk_to_minutes,
            walk_from_minutes: c.walk_from_minutes,
          },
          60,
        );
        return { c, when, plan, error: null };
      } catch (e) {
        return { c, when, plan: null, error: e instanceof Error ? e.message : String(e) };
      }
    }),
  );
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">My commutes</h1>
          <p className="text-slate-600">Your next leave-by time for each saved trip.</p>
        </div>
        <div className="flex gap-2">
          <a className="btn-secondary no-underline" href="/api/commutes/export">Export (JSON)</a>
          {commutes.length > 0 && (
            <form action={removeAllCommutes}>
              <button className="btn-secondary text-red-700" type="submit">Delete all</button>
            </form>
          )}
        </div>
      </div>
      {sp.error && <div className="card border-amber-300 bg-amber-50 text-sm">{ERRORS[sp.error] ?? sp.error}</div>}
      {plans.length === 0 && <p className="text-slate-600">No saved commutes yet. Add one below.</p>}
      {plans.map(({ c, when, plan, error }) => (
        <section key={c.id} className="space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">
              {c.label} <span className="font-normal text-slate-500">· {dayNames(c.days)}, arrive by {c.arrive_by}{when ? ` · next: ${when.slice(0, 10)}` : ""}</span>
            </h2>
            <form action={removeCommute}>
              <input type="hidden" name="id" value={c.id} />
              <button className="btn-secondary" type="submit">Delete</button>
            </form>
          </div>
          {plan ? (
            <LeaveByCard r={plan} originName={names[c.origin]} destinationName={names[c.destination]} />
          ) : (
            <div className="card text-sm text-amber-900">Could not plan this trip: {error}</div>
          )}
        </section>
      ))}
      <form action={saveCommute} className="card space-y-4">
        <h2 className="font-semibold">Add a commute</h2>
        <label className="label">
          Name
          <input className="field" name="label" placeholder="Work" maxLength={60} required />
        </label>
        <StationPicker stations={stations} />
        <div className="grid gap-3 sm:grid-cols-4">
          <label className="label">
            Arrive by
            <input className="field" type="time" name="arrive_by" defaultValue="09:00" required />
          </label>
          <label className="label">
            Walk to station (min)
            <input className="field" type="number" min={0} max={60} name="walk_to_minutes" defaultValue={5} />
          </label>
          <label className="label">
            Walk from station (min)
            <input className="field" type="number" min={0} max={60} name="walk_from_minutes" defaultValue={0} />
          </label>
          <label className="label">
            On time on
            <select className="field" name="confidence" defaultValue="0.9">
              <option value="0.8">80% of days</option>
              <option value="0.9">90% of days</option>
              <option value="0.95">95% of days</option>
            </select>
          </label>
        </div>
        <fieldset className="flex flex-wrap gap-3 text-sm">
          <legend className="label mb-1">Days</legend>
          {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => (
            <label key={d} className="flex items-center gap-1">
              <input type="checkbox" name="days" value={i + 1} defaultChecked={i < 5} /> {d}
            </label>
          ))}
        </fieldset>
        <button className="btn" type="submit">Save commute</button>
        <p className="text-xs text-slate-500">
          Saved commutes are private to you: they are never shown publicly or served by the
          public API. Export or delete them any time.
        </p>
      </form>
    </div>
  );
}
