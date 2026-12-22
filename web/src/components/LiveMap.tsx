"use client";

import "leaflet/dist/leaflet.css";
import { useEffect, useRef, useState } from "react";
import { CircleMarker, MapContainer, Popup, TileLayer, useMap } from "react-leaflet";
import type { Vehicle } from "@/lib/types";

const ROUTES: Record<string, string[]> = {
  Red: ["Red"],
  Orange: ["Orange"],
  Blue: ["Blue"],
  Green: ["Green-B", "Green-C", "Green-D", "Green-E"],
  Mattapan: ["Mattapan"],
};

/** Zoom to the vehicles once, when the first ones arrive (a terminus can be off-screen). */
function FitOnce({ points }: { points: [number, number][] }) {
  const map = useMap();
  const done = useRef(false);
  useEffect(() => {
    if (done.current || points.length === 0) return;
    done.current = true;
    if (points.length === 1) map.setView(points[0], 13);
    else map.fitBounds(points, { padding: [40, 40], maxZoom: 14 });
  }, [map, points]);
  return null;
}

/** Vehicles on a line, refreshed every 15 s; OpenStreetMap tiles (free, with attribution). */
export default function LiveMap({ line, color }: { line: string; color: string }) {
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [updated, setUpdated] = useState<string>("");
  useEffect(() => {
    let live = true;
    async function load() {
      const all: Vehicle[] = [];
      for (const route of ROUTES[line] ?? [line]) {
        const res = await fetch(`/api/live?kind=vehicles&route=${route}`);
        if (res.ok) all.push(...(await res.json()).data);
      }
      if (live) {
        setVehicles(all);
        setUpdated(new Date().toLocaleTimeString());
      }
    }
    load();
    const t = setInterval(load, 15_000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [line]);
  const located = vehicles.filter((v) => v.lat !== null && v.lon !== null);
  return (
    <div>
      <MapContainer center={[42.355, -71.07]} zoom={12} className="h-[520px] w-full rounded-xl">
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitOnce points={located.map((v) => [v.lat as number, v.lon as number])} />
        {located
          .map((v) => (
            <CircleMarker
              key={v.vehicle_id}
              center={[v.lat as number, v.lon as number]}
              radius={7}
              pathOptions={{ color, fillColor: color, fillOpacity: 0.85 }}
            >
              <Popup>
                Train {v.label ?? v.vehicle_id}
                <br />
                {v.current_status?.replaceAll("_", " ").toLowerCase()}
              </Popup>
            </CircleMarker>
          ))}
      </MapContainer>
      <p className="mt-2 text-xs text-slate-500">
        {vehicles.length} {vehicles.length === 1 ? "vehicle" : "vehicles"} · updated {updated || "…"} · refreshes every 15 s
      </p>
    </div>
  );
}
