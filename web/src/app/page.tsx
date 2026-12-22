import Link from "next/link";
import { Accessibility, ArrowRight, BarChart3, Ghost, Map, Repeat, Sparkles, Star } from "lucide-react";
import { LineStatusBoard } from "@/components/LineStatusBoard";
import { QuickPlan } from "@/components/QuickPlan";
import { TripCard } from "@/components/TripCard";
import { api } from "@/lib/api";
import { currentUserId } from "@/lib/auth";
import { listCommutes } from "@/lib/commutes";
import { nextArriveBy, pct } from "@/lib/format";
import type { Station } from "@/lib/network";
import { plannerStations, stationNames } from "@/lib/stations";
import type { AccessAlert, GhostSummary, LineStatus, Trip } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

function greeting(): string {
  const h = Number(new Date().toLocaleString("en-US", { timeZone: "America/New_York", hour: "numeric", hourCycle: "h23" }));
  return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

async function nextTrip(uid: string | null): Promise<{ label: string; trip: Trip; walkTo: number; walkFrom: number } | null> {
  if (!uid) return null;
  try {
    const commutes = await listCommutes(uid);
    const upcoming = commutes
      .map((c) => ({ c, when: nextArriveBy(c.arrive_by, c.days) }))
      .filter((x) => x.when)
      .sort((a, b) => a.when!.localeCompare(b.when!));
    const first = upcoming[0];
    if (!first) return null;
    const trip = await api<Trip>("v1/planner/trip", {
      origin: first.c.origin,
      destination: first.c.destination,
      arrive_by: first.when!,
      confidence: first.c.confidence,
      walk_to_minutes: first.c.walk_to_minutes,
      walk_from_minutes: first.c.walk_from_minutes,
    }, 60);
    return { label: first.c.label, trip, walkTo: first.c.walk_to_minutes, walkFrom: first.c.walk_from_minutes };
  } catch {
    return null;
  }
}

export default async function Home() {
  const uid = await currentUserId().catch(() => null);
  const [stations, status, ghosts, access, mine] = await Promise.all([
    plannerStations().catch(() => [] as Station[]),
    api<{ data: LineStatus[] }>("v1/live/status", {}, 60).then((r) => r.data).catch(() => null),
    api<GhostSummary[]>("v1/ghost-trips/summary").catch(() => [] as GhostSummary[]),
    api<{ data: AccessAlert[] }>("v1/live/accessibility", {}, 120).then((r) => r.data).catch(() => [] as AccessAlert[]),
    nextTrip(uid),
  ]);
  const bus = ghosts.find((g) => g.mode === "bus");
  const elevators = access.filter((a) => a.effect === "ELEVATOR_CLOSURE").length;
  const names = stationNames(stations);
  return (
    <div className="space-y-8">
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-brand-900 via-[#27237a] to-brand-700 p-6 text-white sm:p-8">
        <div className="pointer-events-none absolute -right-10 top-0 hidden h-full w-72 opacity-30 sm:block" aria-hidden="true">
          {["#DA291C", "#ED8B00", "#00843D", "#003DA5"].map((c, i) => (
            <span key={c} className="absolute h-3 rounded-full" style={{ background: c, top: `${10 + i * 7}%`, left: `${i * 8}%`, right: 0 }} />
          ))}
        </div>
        <p className="text-sm text-brand-100">{greeting()}</p>
        <h1 className="mt-1 max-w-xl text-3xl font-bold leading-tight tracking-tight sm:text-4xl">
          Know when to leave. Not when the timetable says.
        </h1>
        <p className="mt-2 max-w-xl text-brand-100">
          Leave-by times from a year of real MBTA trips, with changes and Green Line branches, live line status and elevator
          outages, in one place.
        </p>
        <div className="relative z-10 mt-5 rounded-2xl bg-white p-4 text-slate-900 shadow-lg sm:p-5">
          {stations.length ? <QuickPlan stations={stations} /> : <p className="text-sm">The planner is starting up; try again shortly.</p>}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <div className="space-y-6">
          {mine ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold">Your next trip</h2>
                <Link href="/commutes" className="text-sm">All my trips</Link>
              </div>
              <TripCard trip={mine.trip} names={names} walkTo={mine.walkTo} walkFrom={mine.walkFrom} access={access} title={mine.label} />
            </div>
          ) : (
            <Link href="/commutes" className="card card-hover flex items-center gap-4 no-underline">
              <span className="rounded-xl bg-amber-100 p-3 text-amber-700"><Star /></span>
              <span className="flex-1">
                <span className="block font-semibold text-slate-900">Save your commute</span>
                <span className="block text-sm text-slate-600">
                  {uid ? "Add your daily trip and see when to leave the moment you open the app." : "Sign in to save trips and see your next leave-by time right here."}
                </span>
              </span>
              <ArrowRight className="text-slate-400" />
            </Link>
          )}
          <section>
            <h2 className="mb-3 text-lg font-semibold">What makes TransitIQ different</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <Feature icon={Sparkles} title="Leave-by you can trust" href="/plan"
                text="Learned from a year of real trips: the time that gets you there on 9 of 10 days, not the timetable's best case." />
              <Feature icon={Repeat} title="Changes and branches" href="/plan?origin=place-lngmd&destination=place-alfcl"
                text="LMA to Alewife? Green to Park Street, then Red, with time to switch platforms. Tells you which B, C, D or E trains work." />
              <Feature icon={BarChart3} title="Best time to go" href="/plan"
                text="See how much time to allow for every arrival time around yours, and when the trip is quickest." />
              <Feature icon={Accessibility} title="Step-free warnings" href="/accessibility"
                text={elevators ? `${elevators} elevators are out right now. Your trips flag any outage at stations you use.` : "Your trips flag elevator and escalator outages at the stations you use."} />
              <Feature icon={Ghost} title="Ghost trips" href="/ghost-trips"
                text={bus?.ghost_rate != null ? `${pct(bus.ghost_rate, 1)} of judged bus trips were scheduled but never ran. See which routes.` : "Scheduled trips that never ran: which routes, how often."} />
              <Feature icon={Map} title="Live map, every mode" href="/map"
                text="Trains on real track shapes with direction arrows; Green branches, Silver Line, buses and Commuter Rail." />
            </div>
          </section>
        </div>
        <div className="order-first space-y-6 lg:order-none">
          {status ? (
            <LineStatusBoard rows={status} />
          ) : (
            <div className="card text-sm text-slate-600">Live line status is unavailable right now.</div>
          )}
          <Link href="/lines" className="card card-hover block no-underline">
            <p className="eyebrow">Line report cards</p>
            <p className="mt-1 font-semibold text-slate-900">Which line keeps its promises?</p>
            <p className="text-sm text-slate-600">Grades from how often the next train really came on time, by hour of the day.</p>
          </Link>
        </div>
      </div>
    </div>
  );
}

function Feature({ icon: Icon, title, text, href }: { icon: typeof Star; title: string; text: string; href: string }) {
  return (
    <Link href={href} className="card card-hover block p-4 no-underline">
      <span className="mb-2 inline-flex rounded-lg bg-brand-50 p-2 text-brand-600"><Icon size={18} /></span>
      <p className="font-semibold text-slate-900">{title}</p>
      <p className="mt-0.5 text-sm text-slate-600">{text}</p>
    </Link>
  );
}
