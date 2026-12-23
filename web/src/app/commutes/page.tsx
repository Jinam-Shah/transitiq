import { redirect } from "next/navigation";
import { Bell, BellOff, Download, Trash2 } from "lucide-react";
import { GuardCard } from "@/components/GuardCard";
import { JourneyCard } from "@/components/JourneyCard";
import { StopPicker } from "@/components/StopPicker";
import { api } from "@/lib/api";
import { currentUserId } from "@/lib/auth";
import { listCommutes } from "@/lib/commutes";
import { dayNames } from "@/lib/format";
import { deviceCount, getSettings, recentNotices } from "@/lib/guard";
import { commuteJourney } from "@/lib/journeys";
import { PLACE_ID } from "@/lib/plan";
import type { AccessAlert, Place } from "@/lib/types";
import { removeAllCommutes, removeCommute, saveCommute, toggleTripGuard } from "./actions";

export const dynamic = "force-dynamic";
export const metadata = { title: "My trips" };

const WALKS = [0, 2, 5, 8, 10, 15, 20];
const ERRORS: Record<string, string> = {
  invalid: "Please give the trip a name, pick both stops from the suggestions, and at least one day.",
  "same-station": "From and To must be different places.",
  full: "You can save up to 20 trips.",
  guard: "Those Commute Guard settings didn't look right; please check them.",
  "guard-email": "Add an email address to get email from Commute Guard.",
};

async function lookup(id?: string): Promise<Place | null> {
  if (!id || !PLACE_ID.test(id)) return null;
  return api<Place>("v1/places/lookup", { id }, 3600).catch(() => null);
}

export default async function CommutesPage({ searchParams }: {
  searchParams: Promise<Record<string, string | undefined>>;
}) {
  const uid = await currentUserId();
  const sp = await searchParams;
  if (!uid) {
    const back = `/commutes${sp.origin ? `?${new URLSearchParams(sp as Record<string, string>)}` : ""}`;
    redirect(`/api/auth/signin?callbackUrl=${encodeURIComponent(back)}`);
  }
  const commutes = await listCommutes(uid);
  const [plans, from, to, settings, devices, notices] = await Promise.all([
    Promise.all(commutes.map(async (c) => ({ c, ...(await commuteJourney(c)) }))),
    lookup(sp.origin),
    lookup(sp.destination),
    getSettings(uid),
    deviceCount(uid),
    recentNotices(uid),
  ]);
  const guardMessage = sp.saved === "guard" ? "Saved." : sp.test ? `Test sent: ${sp.test}` : null;
  const ids = [
    ...new Set(plans.flatMap((p) => p.data?.options[0].legs.flatMap((l) => (l.kind === "ride" ? [l.from.station_id, l.to.station_id] : [])) ?? [])),
  ].filter(Boolean) as string[];
  const access = ids.length
    ? await api<{ data: AccessAlert[] }>("v1/live/accessibility", { station: ids.slice(0, 20) }, 120)
        .then((r) => r.data)
        .catch(() => [] as AccessAlert[])
    : [];
  const sorted = [...plans].sort((a, b) => (a.data?.options[0].depart ?? "9").localeCompare(b.data?.options[0].depart ?? "9"));
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-3xl font-bold tracking-tight">My trips</h1>
        <div className="flex gap-2">
          <a className="btn-secondary" href="/api/commutes/export"><Download size={16} /> Export</a>
          {commutes.length > 0 && (
            <form action={removeAllCommutes}>
              <button className="btn-secondary text-red-700" type="submit" title="Your trips, Commute Guard settings, devices and notification history"><Trash2 size={16} /> Delete all my data</button>
            </form>
          )}
        </div>
      </div>
      {sp.error && <div className="card border-amber-300 bg-amber-50 text-sm">{ERRORS[sp.error] ?? sp.error}</div>}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div className="space-y-6">
          {plans.length === 0 && (
            <div className="card text-slate-600">
              No saved trips yet. Add one here, or plan a trip and tap <b>Save to My trips</b>.
            </div>
          )}
          {sorted.map(({ c, data, error }) =>
            data ? (
              <JourneyCard
                key={c.id}
                j={data.options[0]}
                fromLabel={data.from.name}
                toLabel={data.to.name}
                title={c.label}
                access={access}
                actions={
                  <span className="flex items-center gap-2">
                    <span className="text-xs text-slate-500">{dayNames(c.days)} · arrive {c.arrive_by}</span>
                    <form action={toggleTripGuard}>
                      <input type="hidden" name="id" value={c.id} />
                      <input type="hidden" name="on" value={String(!c.guard)} />
                      <button
                        className={`btn-ghost ${c.guard ? "text-brand-600" : "text-slate-400"}`}
                        type="submit"
                        aria-label={c.guard ? `Stop guarding ${c.label}` : `Guard ${c.label}`}
                        title={c.guard ? "Commute Guard is on for this trip" : "Commute Guard is off for this trip"}
                      >
                        {c.guard ? <Bell size={16} /> : <BellOff size={16} />}
                      </button>
                    </form>
                    <form action={removeCommute}>
                      <input type="hidden" name="id" value={c.id} />
                      <button className="btn-ghost text-red-700" type="submit" aria-label={`Delete ${c.label}`}><Trash2 size={16} /></button>
                    </form>
                  </span>
                }
              />
            ) : (
              <div key={c.id} className="card flex items-center justify-between text-sm text-amber-900">
                <span><b>{c.label}</b>: could not plan this trip ({error}).</span>
                <form action={removeCommute}>
                  <input type="hidden" name="id" value={c.id} />
                  <button className="btn-ghost text-red-700" type="submit">Delete</button>
                </form>
              </div>
            ),
          )}
        </div>
        <div className="space-y-6">
        <GuardCard
          settings={settings}
          vapidKey={process.env.TRANSITIQ_VAPID_PUBLIC_KEY || null}
          devices={devices}
          notices={notices}
          message={guardMessage}
        />
        <form action={saveCommute} className="card space-y-4" id="add">
          <h2 className="text-lg font-semibold">Add a trip</h2>
          <label className="label">
            Name
            <input className="field" name="label" placeholder="Work, Gym, Temple…" maxLength={60} required />
          </label>
          <StopPicker name="origin" label="From" initial={from} nearMe />
          <StopPicker name="destination" label="To" initial={to} />
          <div className="grid grid-cols-2 gap-3">
            <label className="label">
              Arrive by
              <input className="field" type="time" name="arrive_by" defaultValue={sp.arrive ?? "09:00"} required />
            </label>
            <label className="label">
              Margin
              <select className="field" name="confidence" defaultValue={sp.confidence ?? "0.9"}>
                <option value="0.8">Normal</option>
                <option value="0.9">Safe</option>
                <option value="0.95">Extra safe</option>
              </select>
            </label>
            <label className="label">
              Walk to first stop
              <select className="field" name="walk_to_minutes" defaultValue={sp.walk_to ?? "0"}>
                {WALKS.map((m) => <option key={m} value={m}>{m ? `${m} min` : "None"}</option>)}
              </select>
            </label>
            <label className="label">
              Walk after last stop
              <select className="field" name="walk_from_minutes" defaultValue={sp.walk_from ?? "0"}>
                {WALKS.map((m) => <option key={m} value={m}>{m ? `${m} min` : "None"}</option>)}
              </select>
            </label>
          </div>
          <fieldset>
            <legend className="label mb-1">Days</legend>
            <div className="flex flex-wrap gap-1.5">
              {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => (
                <label key={d} className="chip cursor-pointer px-2.5 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-600 has-[:checked]:text-white">
                  <input type="checkbox" name="days" value={i + 1} defaultChecked={i < 5} className="sr-only" /> {d}
                </label>
              ))}
            </div>
          </fieldset>
          <button className="btn w-full" type="submit">Save trip</button>
          <p className="text-xs text-slate-500">Private to you. Export or delete any time.</p>
        </form>
        </div>
      </div>
    </div>
  );
}
