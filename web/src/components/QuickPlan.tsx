"use client";

import { useState } from "react";
import { Search } from "lucide-react";
import { FromTo } from "@/components/StationSearch";
import type { Station } from "@/lib/network";

/** Home-screen planner: From, To, arrive in N minutes or at a time -> /plan. */
export function QuickPlan({ stations }: { stations: Station[] }) {
  const [when, setWhen] = useState("09:00");
  return (
    <form
      action="/plan"
      method="get"
      className="space-y-3"
      onSubmit={(e) => {
        const form = e.currentTarget;
        const now = new Date();
        const today = now.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
        const nowHm = now.toLocaleTimeString("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
        // a time already past today means tomorrow
        const day = when <= nowHm ? new Date(now.getTime() + 86_400_000).toLocaleDateString("en-CA", { timeZone: "America/New_York" }) : today;
        (form.elements.namedItem("arrive_by") as HTMLInputElement).value = `${day}T${when}`;
      }}
    >
      <FromTo stations={stations} />
      <div className="flex flex-wrap items-end gap-3">
        <label className="label">
          Arrive by
          <input className="field w-36" type="time" value={when} onChange={(e) => setWhen(e.target.value)} required />
        </label>
        <input type="hidden" name="arrive_by" />
        <input type="hidden" name="walk_to_minutes" value="5" />
        <button className="btn flex-1 sm:flex-none sm:px-6" type="submit">
          <Search size={16} /> When should I leave?
        </button>
      </div>
    </form>
  );
}
