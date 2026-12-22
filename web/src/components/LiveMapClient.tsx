"use client";

import dynamic from "next/dynamic";

// Leaflet needs `window`; load the map only in the browser.
export const MapExplorerClient = dynamic(() => import("@/components/MapExplorer"), {
  ssr: false,
  loading: () => <div className="h-[620px] animate-pulse rounded-2xl bg-slate-200" />,
});
