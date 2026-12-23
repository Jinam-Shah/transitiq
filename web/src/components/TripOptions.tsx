"use client";

import { useState } from "react";

/** Route options as tabs (like a maps app): a summary card per option, the chosen one below. */
export function TripOptions({ tabs, children }: { tabs: React.ReactNode[]; children: React.ReactNode[] }) {
  const [chosen, setChosen] = useState(0);
  return (
    <div className="space-y-4">
      {tabs.length > 1 && (
        <div className="grid gap-2 sm:grid-cols-3" role="tablist" aria-label="Route options">
          {tabs.map((tab, i) => (
            <button
              key={i}
              type="button"
              role="tab"
              aria-selected={i === chosen}
              onClick={() => setChosen(i)}
              className={`rounded-2xl border bg-white p-3 text-left transition ${
                i === chosen ? "border-brand-600 ring-4 ring-brand-100" : "border-slate-200 hover:border-slate-300"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
      )}
      {children.map((child, i) => (
        <div key={i} hidden={i !== chosen} role="tabpanel">
          {child}
        </div>
      ))}
    </div>
  );
}
