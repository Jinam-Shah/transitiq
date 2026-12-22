// Small pure helpers, shared by pages and tested in format.test.ts.

export const LINES = ["Red", "Orange", "Blue", "Green", "Mattapan"] as const;
export const LINE_COLORS: Record<string, string> = {
  Red: "#DA291C",
  Orange: "#ED8B00",
  Blue: "#003DA5",
  Green: "#00843D",
  Mattapan: "#DA291C",
};

export function pct(x: number | null | undefined, digits = 0): string {
  return x === null || x === undefined || Number.isNaN(x) ? "–" : `${(x * 100).toFixed(digits)}%`;
}

export function minutes(x: number | null | undefined): string {
  return x === null || x === undefined ? "–" : `${Math.round(x)} min`;
}

/** "8:31 AM" from an ISO time with an offset, shown in Boston time. */
export function clockTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  return new Date(iso).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "America/New_York",
  });
}

/** Minutes from now until an ISO time ("now" for <= 0). */
export function minutesUntil(iso: string | null, now: Date = new Date()): string {
  if (!iso) return "–";
  const m = Math.round((new Date(iso).getTime() - now.getTime()) / 60000);
  return m <= 0 ? "now" : `${m} min`;
}

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function dayNames(days: number[]): string {
  const sorted = [...days].sort((a, b) => a - b);
  if (sorted.join() === "1,2,3,4,5") return "Weekdays";
  if (sorted.length === 7) return "Every day";
  return sorted.map((d) => DAY_NAMES[d - 1]).join(", ");
}

/** Boston wall-clock parts for an instant. */
function bostonParts(at: Date) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(at);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return {
    date: `${get("year")}-${get("month")}-${get("day")}`,
    minutes: Number(get("hour")) * 60 + Number(get("minute")),
  };
}

/**
 * The next trip of a saved commute: the first of the next 8 calendar days (Boston time) whose
 * ISO weekday is in `days` and whose arrive-by time is still ahead of `now`. Steps through
 * calendar dates, not 24-hour blocks, so daylight-saving changes cannot skip a day. Returned as
 * a local "YYYY-MM-DDTHH:MM" string, which the API reads as Boston time.
 */
export function nextArriveBy(arriveBy: string, days: number[], now: Date = new Date()): string | null {
  const [h, m] = arriveBy.split(":").map(Number);
  const target = h * 60 + m;
  const today = bostonParts(now);
  const [y, mo, d] = today.date.split("-").map(Number);
  for (let i = 0; i < 8; i++) {
    const day = new Date(Date.UTC(y, mo - 1, d + i));
    const isoDay = day.getUTCDay() === 0 ? 7 : day.getUTCDay();
    if (!days.includes(isoDay)) continue;
    if (i === 0 && today.minutes >= target) continue;
    return `${day.toISOString().slice(0, 10)}T${arriveBy.slice(0, 5)}`;
  }
  return null;
}
