import Link from "next/link";
import { ArrowRight, Star } from "lucide-react";
import { LineStatusBoard } from "@/components/LineStatusBoard";
import { JourneyForm } from "@/components/JourneyForm";
import { TripCard } from "@/components/TripCard";
import { api } from "@/lib/api";
import { currentUserId } from "@/lib/auth";
import { listCommutes } from "@/lib/commutes";
import { nextArriveBy, nextDays, roundedNow } from "@/lib/format";
import type { Station } from "@/lib/network";
import { plannerStations, stationNames } from "@/lib/stations";
import type { AccessAlert, LineStatus, Trip } from "@/lib/types";

// rendered per request (the API is not reachable at build time); data is cached per fetch
export const dynamic = "force-dynamic";

function greeting(): string {
  const h = Number(new Date().toLocaleString("en-US", { timeZone: "America/New_York", hour: "numeric", hourCycle: "h23" }));
  return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

async function nextTrip(uid: string | null): Promise<{ label: string; trip: Trip; walkTo: number; walkFrom: number } | null> {
  if (!uid) return null;
  try {
    const upcoming = (await listCommutes(uid))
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
  const [stations, status, access, mine] = await Promise.all([
    plannerStations().catch(() => [] as Station[]),
    api<{ data: LineStatus[] }>("v1/live/status", {}, 60).then((r) => r.data).catch(() => null),
    api<{ data: AccessAlert[] }>("v1/live/accessibility", {}, 120).then((r) => r.data).catch(() => [] as AccessAlert[]),
    nextTrip(uid),
  ]);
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
        <h1 className="mt-1 max-w-xl text-3xl font-bold leading-tight tracking-tight sm:text-4xl">Where are you going?</h1>
        <div className="relative z-10 mt-5 rounded-2xl bg-white p-4 text-slate-900 shadow-lg sm:p-5">
          {stations.length ? (
            <JourneyForm
              stations={stations}
              values={{ from: "", to: "", mode: "now", day: nextDays(1)[0].value, time: roundedNow() }}
              days={nextDays(7)}
            />
          ) : (
            <p className="text-sm">The planner is starting up; try again shortly.</p>
          )}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <div className="space-y-3">
          {mine ? (
            <>
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold">Your next trip</h2>
                <Link href="/commutes" className="text-sm">All my trips</Link>
              </div>
              <TripCard trip={mine.trip} names={names} walkTo={mine.walkTo} walkFrom={mine.walkFrom} access={access} title={mine.label} />
            </>
          ) : (
            <Link href="/commutes" className="card card-hover flex items-center gap-4 no-underline">
              <span className="rounded-xl bg-amber-100 p-3 text-amber-700"><Star /></span>
              <span className="flex-1">
                <span className="block font-semibold text-slate-900">Save your commute</span>
                <span className="block text-sm text-slate-600">
                  {uid ? "See when to leave the moment you open the app." : "Sign in to save trips and see your next leave-by time here."}
                </span>
              </span>
              <ArrowRight className="text-slate-400" />
            </Link>
          )}
        </div>
        <div className={mine ? "" : "order-first lg:order-none"}>
          {status ? (
            <LineStatusBoard rows={status} />
          ) : (
            <div className="card text-sm text-slate-600">Live line status is unavailable right now.</div>
          )}
        </div>
      </div>
    </div>
  );
}
