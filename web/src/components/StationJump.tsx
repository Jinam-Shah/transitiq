"use client";

import { useRouter } from "next/navigation";
import { StationSearch } from "@/components/StationSearch";
import type { Station } from "@/lib/network";

/** Pick a station, go to its page. */
export function StationJump({ stations }: { stations: Station[] }) {
  const router = useRouter();
  return (
    <StationSearch
      stations={stations}
      name="station"
      label="Find a station"
      placeholder="Park Street, Harvard, LMA…"
      autoFocus
      onSelect={(s) => s && router.push(`/stations/${s.id}`)}
    />
  );
}
