import Link from "next/link";
import { redirect } from "next/navigation";
import { Download, Trash2 } from "lucide-react";
import { FromTo } from "@/components/StationSearch";
import { TripCard } from "@/components/TripCard";
import { api } from "@/lib/api";
import { currentUserId } from "@/lib/auth";
import { listCommutes } from "@/lib/commutes";
import { dayNames, nextArriveBy } from "@/lib/format";
import type { Station } from "@/lib/network";
import { plannerStations, stationNames } from "@/lib/stations";
import type { AccessAlert, Trip } from "@/lib/types";
import { removeAllCommutes, removeCommute, saveCommute } from "./actions";

export const dynamic = "force-dynamic";
export const metadata = { title: "My trips" };

const ERRORS: Record<string, string> = {
  invalid: "Please fill in every field, pick both stations from the suggestions, and at least one day.",
  "same-station": "From and To must be different stations.",
  full: "You can save up to 20 trips.",
};

export default async function CommutesPage({ searchParams }: {
  searchParams: Promise<Record<string, string | undefined>>;
}) {
  const uid = await currentUserId();
  const sp = await searchParams;
  if (!uid) {
    const back = `/commutes${sp.origin ? `?${new URLSearchParams(sp as Record<string, string>)}` : ""}`;
    redirect(`/api/auth/signin?callbackUrl=${encodeURIComponent(back)}`);
  }
  const [commutes, stations] = await Promise.all([
    listCommutes(uid),
    plannerStations().catch(() => [] as Station[]),
  ]);
  const names = stationNames(stations);
  const plans = await Promise.all(
    commutes.map(async (c) => {
      const when = nextArriveBy(c.arrive_by, c.days);
      if (!when) return { c, trip: null as Trip | null, error: "no upcoming day" };
      try {
        const trip = await api<Trip>(
          "v1/planner/trip",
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
        return { c, trip, error: null };
      } catch (e) {
        return { c, trip: null, error: e instanceof Error ? e.message : String(e) };
      }
    }),
  );
  const ids = [...new Set(plans.flatMap((p) => p.trip?.legs.flatMap((l) => [l.origin, l.destination]) ?? []))];
  const access = ids.length
    ? await api<{ data: AccessAlert[] }>("v1/live/accessibility", { station: ids.slice(0, 20) }, 120)
        .then((r) => r.data)
        .catch(() => [] as AccessAlert[])
    : [];
  const sorted = [...plans].sort((a, b) => (a.trip?.leave_by ?? "9").localeCompare(b.trip?.leave_by ?? "9"));
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">My trips</h1>
          <p className="mt-1 text-slate-600">Your saved commutes, each with its next leave-by time. Soonest first.</p>
        </div>
        <div className="flex gap-2">
          <a className="btn-secondary" href="/api/commutes/export"><Download size={16} /> Export</a>
          {commutes.length > 0 && (
            <form action={removeAllCommutes}>
              <button className="btn-secondary text-red-700" type="submit"><Trash2 size={16} /> Delete all</button>
            </form>
          )}
        </div>
      </div>
      {sp.error && <div className="card border-amber-300 bg-amber-50 text-sm">{ERRORS[sp.error] ?? sp.error}</div>}
      {plans.length === 0 && (
        <div className="card text-slate-600">
          No saved trips yet. Add your commute below, or plan a trip and tap <b>Save to My trips</b>.
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        {sorted.map(({ c, trip, error }) => (
          <section key={c.id} className="space-y-2">
            {trip ? (
              <TripCard
                trip={trip}
                names={names}
                walkTo={c.walk_to_minutes}
                walkFrom={c.walk_from_minutes}
                access={access}
                title={c.label}
                actions={
                  <span className="flex items-center gap-2">
                    <span className="text-xs text-slate-500">{dayNames(c.days)}, arrive {c.arrive_by}</span>
                    <form action={removeCommute}>
                      <input type="hidden" name="id" value={c.id} />
                      <button className="btn-ghost text-red-700" type="submit" aria-label={`Delete ${c.label}`}><Trash2 size={16} /></button>
                    </form>
                  </span>
                }
              />
            ) : (
              <div className="card flex items-center justify-between text-sm text-amber-900">
                <span><b>{c.label}</b>: could not plan this trip ({error}).</span>
                <form action={removeCommute}>
                  <input type="hidden" name="id" value={c.id} />
                  <button className="btn-ghost text-red-700" type="submit">Delete</button>
                </form>
              </div>
            )}
          </section>
        ))}
      </div>
      <form action={saveCommute} className="card space-y-4" id="add">
        <h2 className="text-lg font-semibold">Add a trip</h2>
        <label className="label">
          Name
          <input className="field" name="label" placeholder="Work, Gym, Mom's…" maxLength={60} required />
        </label>
        <FromTo stations={stations} origin={sp.origin} destination={sp.destination} />
        <div className="grid gap-3 sm:grid-cols-4">
          <label className="label">
            Arrive by
            <input className="field" type="time" name="arrive_by" defaultValue={sp.arrive ?? "09:00"} required />
          </label>
          <label className="label">
            Walk to station (min)
            <input className="field" type="number" min={0} max={60} name="walk_to_minutes" defaultValue={sp.walk_to ?? 5} />
          </label>
          <label className="label">
            Walk at the end (min)
            <input className="field" type="number" min={0} max={60} name="walk_from_minutes" defaultValue={sp.walk_from ?? 0} />
          </label>
          <label className="label">
            On time on
            <select className="field" name="confidence" defaultValue={sp.confidence ?? "0.9"}>
              <option value="0.8">80% of days</option>
              <option value="0.9">90% of days</option>
              <option value="0.95">95% of days</option>
            </select>
          </label>
        </div>
        <fieldset>
          <legend className="label mb-1">Days</legend>
          <div className="flex flex-wrap gap-2">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => (
              <label key={d} className="chip cursor-pointer has-[:checked]:border-brand-600 has-[:checked]:bg-brand-600 has-[:checked]:text-white">
                <input type="checkbox" name="days" value={i + 1} defaultChecked={i < 5} className="sr-only" /> {d}
              </label>
            ))}
          </div>
        </fieldset>
        <button className="btn" type="submit">Save trip</button>
        <p className="text-xs text-slate-500">
          Saved trips are private to you: never shown publicly or served by the public API. Export or delete them any time.{" "}
          <Link href="/plan">Plan a one-off trip instead.</Link>
        </p>
      </form>
    </div>
  );
}
