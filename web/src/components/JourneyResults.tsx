"use client";

import { useState } from "react";
import { JourneyCard, JourneySummary } from "@/components/JourneyCard";
import { JourneyMapClient } from "@/components/LiveMapClient";
import Link from "next/link";
import { Star } from "lucide-react";
import type { AccessAlert, JourneysResponse } from "@/lib/types";

/** Options as tabs; the chosen one step by step, with its map beside it. */
export function JourneyResults({
  data,
  live,
  access = [],
  saveHrefs = [],
}: {
  data: JourneysResponse;
  live: boolean;
  access?: AccessAlert[];
  saveHrefs?: string[];
}) {
  const [chosen, setChosen] = useState(0);
  const j = data.options[chosen];
  return (
    <div className="space-y-4">
      {data.options.length > 1 && (
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4" role="tablist" aria-label="Route options">
          {data.options.map((o, i) => (
            <button
              key={i}
              type="button"
              role="tab"
              aria-selected={i === chosen}
              onClick={() => setChosen(i)}
              className={`rounded-2xl border bg-white p-3 text-left transition ${i === chosen ? "border-brand-600 ring-4 ring-brand-100" : "border-slate-200 hover:border-slate-300"}`}
            >
              <JourneySummary j={o} best={i === 0} />
            </button>
          ))}
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
        <JourneyCard
          j={j}
          fromLabel={data.from.name}
          toLabel={data.to.name}
          live={live}
          access={access}
          actions={
            saveHrefs[chosen] ? (
              <Link href={saveHrefs[chosen]} className="btn-secondary">
                <Star size={16} /> Save to My trips
              </Link>
            ) : undefined
          }
        />
        <div className="lg:sticky lg:top-20 lg:self-start">
          <JourneyMapClient j={j} from={[data.from.lat, data.from.lon]} to={[data.to.lat, data.to.lon]} />
        </div>
      </div>
    </div>
  );
}
