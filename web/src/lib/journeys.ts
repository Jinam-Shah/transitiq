import "server-only";
import { api } from "@/lib/api";
import type { Commute } from "@/lib/commutes";
import { nextArriveBy } from "@/lib/format";
import type { JourneysResponse } from "@/lib/types";

/** The next trip of a saved commute: the best option arriving by its time on its next day. */
export async function commuteJourney(c: Commute): Promise<{ data: JourneysResponse | null; error: string | null }> {
  const when = nextArriveBy(c.arrive_by, c.days);
  if (!when) return { data: null, error: "no upcoming day" };
  try {
    const data = await api<JourneysResponse>(
      "v1/journeys",
      {
        from: c.origin,
        to: c.destination,
        arrive_by: when,
        walk_to_minutes: c.walk_to_minutes,
        walk_from_minutes: c.walk_from_minutes,
        confidence: c.confidence,
      },
      60,
    );
    return data.options.length ? { data, error: null } : { data: null, error: "no MBTA trip at that time" };
  } catch (e) {
    return { data: null, error: e instanceof Error ? e.message : String(e) };
  }
}
