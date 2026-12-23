// Reading the planner's query string (shared by /plan and tested in plan.test.ts).
import { bostonLocal, nextDays, roundedNow } from "@/lib/format";
import type { PlanValues } from "@/components/PlanForm";

export type Search = Record<string, string | undefined>;

/** Form values from the URL; an old-style `arrive_by=YYYY-MM-DDTHH:MM` still works. */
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
  const num = (v: string | undefined, d: string) => (v !== undefined && /^\d{1,2}$/.test(v) ? v : d);
  return {
    origin: sp.origin || undefined,
    destination: sp.destination || undefined,
    mode: mode ?? "now",
    day: day && /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : days[0].value,
    time: time && /^\d{2}:\d{2}$/.test(time) ? time : mode === "arrive" ? "09:00" : roundedNow(now),
    walk_to: num(sp.walk_to ?? sp.walk_to_minutes, "5"),
    walk_from: num(sp.walk_from ?? sp.walk_from_minutes, "0"),
    confidence: ["0.8", "0.9", "0.95"].includes(sp.confidence ?? "") ? sp.confidence! : "0.9",
  };
}

/** The API query for /v1/planner/trips. */
export function tripsQuery(v: PlanValues, now: Date = new Date()) {
  const when = v.mode === "now" ? { depart_at: bostonLocal(now) } : v.mode === "depart" ? { depart_at: `${v.day}T${v.time}` } : { arrive_by: `${v.day}T${v.time}` };
  return {
    origin: v.origin!,
    destination: v.destination!,
    ...when,
    confidence: v.confidence,
    walk_to_minutes: v.walk_to,
    walk_from_minutes: v.walk_from,
  };
}
