// Small pure helpers, shared by pages and tested in format.test.ts.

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

/** "in 23 min", "in 1 h 5 min", "now", "12 min ago" for an ISO time. */
export function countdown(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "";
  const m = Math.round((new Date(iso).getTime() - now.getTime()) / 60000);
  if (m === 0) return "now";
  const abs = Math.abs(m);
  const text = abs >= 60 ? `${Math.floor(abs / 60)} h${abs % 60 ? ` ${abs % 60} min` : ""}` : `${abs} min`;
  return m > 0 ? `in ${text}` : `${text} ago`;
}

/** "Today", "Tomorrow" or "Wed, Dec 23" for an ISO time, in Boston. */
export function dayLabel(iso: string, now: Date = new Date()): string {
  const fmt = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const day = fmt(new Date(iso));
  if (day === fmt(now)) return "Today";
  if (day === fmt(new Date(now.getTime() + 86_400_000))) return "Tomorrow";
  return new Date(iso).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    timeZone: "America/New_York",
  });
}

/** Boston local "YYYY-MM-DDTHH:MM" for an instant (what the API reads as Boston time). */
export function bostonLocal(at: Date = new Date()): string {
  const d = at.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const t = at.toLocaleTimeString("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  return `${d}T${t}`;
}

/** The next `n` service days in Boston: [{ value: "2027-01-05", label: "Today" }, ...]. */
export function nextDays(n = 7, now: Date = new Date()): { value: string; label: string }[] {
  const today = now.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const [y, m, d] = today.split("-").map(Number);
  return Array.from({ length: n }, (_, i) => {
    const day = new Date(Date.UTC(y, m - 1, d + i, 12));
    const value = day.toISOString().slice(0, 10);
    const label =
      i === 0
        ? "Today"
        : i === 1
          ? "Tomorrow"
          : day.toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric", timeZone: "UTC" });
    return { value, label };
  });
}

/** Boston time now, rounded up to the next 5 minutes, as "HH:MM". */
export function roundedNow(now: Date = new Date()): string {
  const t = new Date(Math.ceil(now.getTime() / 300_000) * 300_000);
  return t.toLocaleTimeString("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
}
