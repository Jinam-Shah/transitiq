// The planner's query string, read and turned into an API query (tested in plan.test.ts).
import { bostonLocal, nextDays, roundedNow } from "@/lib/format";

export type Search = Record<string, string | undefined>;

export type PlanValues = {
  from?: string; // place ids (a station "place-..." or a stop id)
  to?: string;
  mode: "now" | "depart" | "arrive";
  day: string;
  time: string;
  walk_to: string;
  walk_from: string;
  confidence: string;
};

export const PLACE_ID = /^[A-Za-z0-9_.:-]{1,64}$/;

/** Form values from the URL; old links (origin/destination, arrive_by) still work. */
export function planValues(sp: Search, now: Date = new Date()): PlanValues {
  const days = nextDays(7, now);
  let mode = (["now", "depart", "arrive"] as const).find((m) => m === sp.mode);
  let day = sp.day;
  let time = sp.time;
  if (sp.arrive_by && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(sp.arrive_by)) {
    mode = "arrive";
    day = sp.arrive_by.slice(0, 10);
    time = sp.arrive_by.slice(11, 16);
  }
  const id = (v: string | undefined) => (v && PLACE_ID.test(v) ? v : undefined);
  const num = (v: string | undefined, d: string) => (v !== undefined && /^\d{1,2}$/.test(v) ? v : d);
  return {
    from: id(sp.from ?? sp.origin),
    to: id(sp.to ?? sp.destination),
    mode: mode ?? "now",
    day: day && /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : days[0].value,
    time: time && /^\d{2}:\d{2}$/.test(time) ? time : mode === "arrive" ? "09:00" : roundedNow(now),
    walk_to: num(sp.walk_to ?? sp.walk_to_minutes, "0"),
    walk_from: num(sp.walk_from ?? sp.walk_from_minutes, "0"),
    confidence: ["0.8", "0.9", "0.95"].includes(sp.confidence ?? "") ? sp.confidence! : "0.9",
  };
}

/** The query for /v1/journeys. */
export function journeysQuery(v: PlanValues, now: Date = new Date()) {
  const when =
    v.mode === "now" ? { depart_at: bostonLocal(now) } : v.mode === "depart" ? { depart_at: `${v.day}T${v.time}` } : { arrive_by: `${v.day}T${v.time}` };
  return {
    from: v.from!,
    to: v.to!,
    ...when,
    walk_to_minutes: v.walk_to,
    walk_from_minutes: v.walk_from,
    confidence: v.confidence,
  };
}

/** Arrival times for "When is it best to go?": 2 hours before to 40 minutes after, every 20. */
export function bestTimeWindow(time: string) {
  const [h, m] = time.split(":").map(Number);
  const t = h * 60 + m;
  const clamp = (v: number) => Math.min(Math.max(v, 5 * 60), 23 * 60 + 40);
  const start = clamp(t - 120);
  const end = clamp(Math.max(start + 60, t + 40));
  const hhmm = (v: number) => `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(v % 60).padStart(2, "0")}`;
  return { start: hhmm(start), end: hhmm(end), step_minutes: 20 };
}
