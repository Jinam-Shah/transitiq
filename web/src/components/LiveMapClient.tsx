"use client";

import dynamic from "next/dynamic";

// Leaflet needs `window`; load the map only in the browser.
export const LiveMapClient = dynamic(() => import("@/components/LiveMap"), {
  ssr: false,
  loading: () => <div className="h-[520px] animate-pulse rounded-xl bg-slate-200" />,
});
