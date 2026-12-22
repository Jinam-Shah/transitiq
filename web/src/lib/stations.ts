import "server-only";
import { api } from "@/lib/api";
import { groupStations, type PlannerStationRow, type Station } from "@/lib/network";

/** Every subway station the planner can answer for, with its lines (cached an hour). */
export async function plannerStations(): Promise<Station[]> {
  return groupStations(await api<PlannerStationRow[]>("v1/planner/stations", {}, 3600));
}

export function stationNames(stations: Station[]): Record<string, string> {
  return Object.fromEntries(stations.map((s) => [s.id, s.name]));
}
