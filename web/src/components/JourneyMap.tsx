"use client";

import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect } from "react";
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { Journey } from "@/lib/types";

function Fit({ points }: { points: [number, number][] }) {
  const map = useMap();
  useEffect(() => {
    if (!points.length) return;
    map.invalidateSize();
    map.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 16 });
  }, [map, points]);
  return null;
}

/** The chosen option on a map: rides in their line colours, walks dashed. */
export default function JourneyMap({ j, from, to }: { j: Journey; from: [number, number]; to: [number, number] }) {
  const pieces: { pts: [number, number][]; color: string; dashed: boolean; label?: string }[] = [];
  let last: [number, number] = from;
  j.legs.forEach((leg, i) => {
    if (leg.kind === "ride") {
      pieces.push({ pts: leg.path, color: leg.color, dashed: false, label: leg.route_short ?? leg.route_name ?? "" });
      last = leg.path[leg.path.length - 1];
    } else {
      // a walk ends where it says, else where the next ride starts, else at the destination
      const next = j.legs[i + 1];
      const target = leg.to && "lat" in leg.to && leg.to.lat !== undefined ? ([leg.to.lat, leg.to.lon] as [number, number]) : null;
      const end: [number, number] = target ?? (next && next.kind === "ride" ? next.path[0] : to);
      if (end[0] !== last[0] || end[1] !== last[1]) pieces.push({ pts: [last, end], color: "#64748b", dashed: true });
      last = end;
    }
  });
  const all = pieces.flatMap((p) => p.pts);
  return (
    <MapContainer center={from} zoom={13} zoomSnap={0.25} className="tiq-map h-[320px] w-full rounded-2xl lg:h-[420px]" zoomControl={false}>
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
      <Fit points={all} />
      {pieces.map((p, i) => (
        <Polyline key={`c${i}`} positions={p.pts} pathOptions={{ color: "#fff", weight: p.dashed ? 5 : 9, opacity: 0.9 }} />
      ))}
      {pieces.map((p, i) => (
        <Polyline key={i} positions={p.pts} pathOptions={{ color: p.color, weight: p.dashed ? 3 : 5, dashArray: p.dashed ? "4 7" : undefined }} />
      ))}
      <CircleMarker center={from} radius={7} pathOptions={{ color: "#fff", weight: 3, fillColor: "#0f172a", fillOpacity: 1 }}>
        <Tooltip>Start</Tooltip>
      </CircleMarker>
      <CircleMarker center={to} radius={7} pathOptions={{ color: "#fff", weight: 3, fillColor: "#4f46e5", fillOpacity: 1 }}>
        <Tooltip>Destination</Tooltip>
      </CircleMarker>
    </MapContainer>
  );
}
