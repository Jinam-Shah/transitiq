"use client";

import { useEffect, useState } from "react";
import { countdown } from "@/lib/format";

/** "in 23 min", updated every 20 s; hidden when the time is more than 12 hours away. */
export function Countdown({ to, prefix = "Leave", className = "" }: { to: string; prefix?: string; className?: string }) {
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 20_000);
    return () => clearInterval(t);
  }, []);
  if (!now) return null;
  const mins = (new Date(to).getTime() - now.getTime()) / 60000;
  if (mins > 12 * 60 || mins < -60) return null;
  const late = mins < 0;
  const soon = !late && mins <= 10;
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold ${
        late ? "bg-red-100 text-red-800" : soon ? "bg-amber-100 text-amber-900" : "bg-emerald-100 text-emerald-800"
      } ${className}`}
    >
      {late ? `${prefix} time passed ${countdown(to, now).replace(" ago", "")} ago` : `${prefix} ${countdown(to, now)}`}
    </span>
  );
}
