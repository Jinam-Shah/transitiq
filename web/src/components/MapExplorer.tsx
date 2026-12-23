"use client";

import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, Tooltip, useMap, useMapEvents } from "react-leaflet";
import { Crosshair, Search } from "lucide-react";
import { minutesUntil } from "@/lib/format";
import type { NetworkRoute, NetworkStation, Prediction, RouteNetwork, Vehicle } from "@/lib/types";

export const PRESETS: Record<string, { label: string; routes: string[] }> = {
  subway: { label: "All subway", routes: ["Red", "Mattapan", "Orange", "Blue", "Green-B", "Green-C", "Green-D", "Green-E"] },
  red: { label: "Red", routes: ["Red", "Mattapan"] },
  orange: { label: "Orange", routes: ["Orange"] },
  blue: { label: "Blue", routes: ["Blue"] },
  green: { label: "Green B·C·D·E", routes: ["Green-B", "Green-C", "Green-D", "Green-E"] },
  silver: { label: "Silver Line", routes: ["741", "742", "743", "751", "749", "746"] },
};

type Loaded = Record<string, RouteNetwork>;
type RouteVehicle = Vehicle & { route_id: string };

const STATUS: Record<string, string> = {
  STOPPED_AT: "Stopped at",
  INCOMING_AT: "Arriving at",
  IN_TRANSIT_TO: "On the way to",
};

function vehicleIcon(color: string, bearing: number | null, small: boolean, zoom: number) {
  // zoomed out over the whole network, big markers hide the lines; grow as you zoom in
  const base = zoom <= 11 ? 14 : zoom <= 12 ? 17 : zoom <= 13 ? 21 : 26;
  const size = small ? Math.max(12, base - 4) : base;
  const arrow =
    bearing === null
      ? `<circle cx="12" cy="12" r="3.2" fill="#fff"/>`
      : `<path d="M12 5.5 L17 16 L12 13.4 L7 16 Z" fill="#fff" transform="rotate(${bearing} 12 12)"/>`;
  return L.divIcon({
    className: "tiq-vehicle",
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    popupAnchor: [0, -size / 2],
    html: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" style="filter:drop-shadow(0 1px 2px rgba(0,0,0,.35))"><circle cx="12" cy="12" r="10.5" fill="${color}" stroke="#fff" stroke-width="2"/>${arrow}</svg>`,
  });
}

function ZoomWatcher({ onZoom }: { onZoom: (z: number) => void }) {
  const map = useMapEvents({ zoomend: () => onZoom(map.getZoom()) });
  useEffect(() => onZoom(map.getZoom()), [map, onZoom]);
  return null;
}

/** Fit the view to what is drawn whenever the selection changes. */
function FitTo({ shapes, token }: { shapes: [number, number][][]; token: string }) {
  const map = useMap();
  const last = useRef("");
  useEffect(() => {
    if (!shapes.length || last.current === token) return;
    last.current = token;
    const pts = shapes.flat();
    if (!pts.length) return;
    map.invalidateSize(); // the container may have just got its final size
    map.fitBounds(L.latLngBounds(pts), { padding: [30, 30], maxZoom: 15 });
  }, [map, shapes, token]);
  return null;
}

function LocateMe({ stations, onNearest }: { stations: NetworkStation[]; onNearest: (s: NetworkStation | null, d: number) => void }) {
  const map = useMap();
  const [me, setMe] = useState<[number, number] | null>(null);
  return (
    <>
      <button
        type="button"
        className="absolute right-3 top-3 z-[1000] rounded-xl bg-white p-2.5 text-slate-700 shadow-md hover:bg-slate-50"
        aria-label="Show my location and the nearest station"
        title="Nearest station"
        onClick={() =>
          navigator.geolocation?.getCurrentPosition(
            (pos) => {
              const here: [number, number] = [pos.coords.latitude, pos.coords.longitude];
              setMe(here);
              map.setView(here, 15);
              let best: NetworkStation | null = null;
              let bestD = Infinity;
              for (const s of stations) {
                const d = map.distance(here, [s.lat, s.lon]);
                if (d < bestD) [best, bestD] = [s, d];
              }
              onNearest(best, bestD);
            },
            () => onNearest(null, -1),
            { enableHighAccuracy: true, timeout: 8000 },
          )
        }
      >
        <Crosshair size={18} />
      </button>
      {me && <CircleMarker center={me} radius={8} pathOptions={{ color: "#fff", weight: 3, fillColor: "#2563eb", fillOpacity: 1 }} />}
    </>
  );
}

function Arrivals({ station }: { station: NetworkStation }) {
  const [rows, setRows] = useState<Prediction[] | null>(null);
  useEffect(() => {
    let live = true;
    fetch(`/api/live?kind=predictions&stop=${station.station_id}`)
      .then((r) => (r.ok ? r.json() : { data: [] }))
      .then((b) => live && setRows(b.data ?? []))
      .catch(() => live && setRows([]));
    return () => {
      live = false;
    };
  }, [station.station_id]);
  const next = (rows ?? []).filter((p) => p.arrival_time || p.departure_time).slice(0, 6);
  return (
    <div className="min-w-48 text-sm">
      <p className="font-semibold">{station.name}</p>
      {!station.wheelchair && <p className="text-xs text-slate-500">Not step-free</p>}
      {rows === null ? (
        <p className="text-slate-500">Loading arrivals…</p>
      ) : next.length === 0 ? (
        <p className="text-slate-500">No predictions right now.</p>
      ) : (
        <ul className="mt-1 space-y-0.5">
          {next.map((p, i) => (
            <li key={i} className="flex justify-between gap-3">
              <span>
                <b>{p.route_id?.replace("Green-", "")}</b> {p.headsign}
              </span>
              <span className="tabular-nums">{p.status ?? minutesUntil(p.arrival_time ?? p.departure_time)}</span>
            </li>
          ))}
        </ul>
      )}
      <a href={`/stations/${station.station_id}`} className="mt-1 inline-block text-xs">Station details</a>
    </div>
  );
}

export default function MapExplorer({
  routes,
  initial,
  toolbar = true,
  height = "h-[calc(100dvh-15rem)] min-h-[420px] md:h-[620px]",
}: {
  routes: NetworkRoute[];
  initial: string[];
  toolbar?: boolean;
  height?: string;
}) {
  const byId = useMemo(() => Object.fromEntries(routes.map((r) => [r.route_id, r])), [routes]);
  const [selected, setSelected] = useState<string[]>(initial);
  const [loaded, setLoaded] = useState<Loaded>({});
  const [vehicles, setVehicles] = useState<RouteVehicle[]>([]);
  const [updated, setUpdated] = useState("");
  const [busQuery, setBusQuery] = useState("");
  const [nearest, setNearest] = useState<string>("");
  const [zoom, setZoom] = useState(12);
  const cache = useRef<Loaded>({});

  // networks (shapes + stations), cached for the session
  useEffect(() => {
    let live = true;
    Promise.all(
      selected.map(async (id) => {
        if (cache.current[id]) return;
        const res = await fetch(`/api/live?kind=network&route=${encodeURIComponent(id)}`);
        if (res.ok) cache.current[id] = (await res.json()).data;
      }),
    ).then(() => {
      if (live) setLoaded(Object.fromEntries(selected.filter((id) => cache.current[id]).map((id) => [id, cache.current[id]])));
    });
    if (toolbar) {
      const url = new URL(window.location.href);
      url.searchParams.set("routes", selected.join(","));
      url.searchParams.delete("line");
      window.history.replaceState(null, "", url);
    }
    return () => {
      live = false;
    };
  }, [selected, toolbar]);

  // vehicles every 15 s
  const loadVehicles = useCallback(async () => {
    // one call for every selected route; each vehicle says which route it is on
    const res = await fetch(`/api/live?kind=vehicles&route=${encodeURIComponent(selected.join(","))}`);
    if (!res.ok) return;
    const list = (await res.json()).data as (Vehicle & { route_id?: string | null })[];
    setVehicles(list.map((v) => ({ ...v, route_id: v.route_id ?? selected[0] })));
    setUpdated(new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" }));
  }, [selected]);
  useEffect(() => {
    loadVehicles();
    const t = setInterval(() => document.visibilityState === "visible" && loadVehicles(), 15_000);
    return () => clearInterval(t);
  }, [loadVehicles]);

  const shapes = useMemo(() => {
    const out: { id: string; color: string; points: [number, number][] }[] = [];
    for (const [id, net] of Object.entries(loaded)) {
      const color = byId[id]?.color ?? "#64748b";
      const seen = new Set<string>();
      for (const p of net.patterns) {
        // one direction is enough to draw the track; keep both if a pattern has no twin
        const key = [...p.stops].sort().join();
        if (seen.has(key)) continue;
        seen.add(key);
        if (p.shape.length) out.push({ id: p.pattern_id, color, points: p.shape });
      }
    }
    return out;
  }, [loaded, byId]);

  const stations = useMemo(() => {
    const m = new Map<string, { s: NetworkStation; colors: Set<string> }>();
    for (const [id, net] of Object.entries(loaded)) {
      for (const s of net.stations) {
        const e = m.get(s.station_id) ?? { s, colors: new Set<string>() };
        e.colors.add(byId[id]?.color ?? "#64748b");
        m.set(s.station_id, e);
      }
    }
    return [...m.values()];
  }, [loaded, byId]);

  const platformName = useCallback(
    (stop: string | null | undefined, route: string) => {
      if (!stop) return null;
      const net = loaded[route];
      const sid = net?.platforms?.[stop] ?? stop;
      return net?.stations.find((s) => s.station_id === sid)?.name ?? null;
    },
    [loaded],
  );

  const busMatches = busQuery
    ? routes
        .filter((r) => r.kind === "bus" || r.kind === "commuter_rail" || r.kind === "ferry")
        .filter((r) => `${r.short_name ?? ""} ${r.name} ${r.long_name ?? ""}`.toLowerCase().includes(busQuery.toLowerCase()))
        .slice(0, 8)
    : [];
  const presetOn = (key: string) => PRESETS[key].routes.join() === selected.join();
  const rail = routes.filter((r) => r.kind === "commuter_rail");
  const token = selected.join();

  return (
    <div className="space-y-3">
      {toolbar && <div className="flex flex-wrap items-center gap-2">
        {Object.entries(PRESETS).map(([key, p]) => (
          <button key={key} type="button" className={`chip ${presetOn(key) ? "chip-active" : ""}`} onClick={() => setSelected(p.routes)}>
            {p.label}
          </button>
        ))}
        <select
          className="chip appearance-none pr-6"
          value=""
          onChange={(e) => e.target.value && setSelected([e.target.value])}
          aria-label="Commuter Rail line"
        >
          <option value="">Commuter Rail…</option>
          {rail.map((r) => (
            <option key={r.route_id} value={r.route_id}>{r.name}</option>
          ))}
        </select>
        <div className="relative">
          <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            className="w-44 rounded-full border border-slate-200 bg-white py-1 pl-8 pr-3 text-sm outline-none focus:border-brand-500"
            placeholder="Bus route, e.g. 39"
            value={busQuery}
            onChange={(e) => setBusQuery(e.target.value)}
            aria-label="Find a bus, rail or ferry route"
          />
          {busMatches.length > 0 && (
            <ul className="absolute z-[1300] mt-1 max-h-72 w-72 overflow-auto rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
              {busMatches.map((r) => (
                <li key={r.route_id}>
                  <button
                    type="button"
                    className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm hover:bg-brand-50"
                    onClick={() => {
                      setSelected([r.route_id]);
                      setBusQuery("");
                    }}
                  >
                    <span className="rounded px-1.5 text-xs font-bold" style={{ background: r.color, color: r.text_color }}>
                      {r.short_name || r.name.slice(0, 3)}
                    </span>
                    <span className="truncate">{r.long_name ?? r.name}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>}

      <div className="relative overflow-hidden rounded-2xl border border-slate-200 shadow-sm">
        <MapContainer center={[42.355, -71.07]} zoom={12} zoomSnap={0.25} className={`tiq-map w-full ${height}`} zoomControl={false}>
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            maxZoom={19}
          />
          <ZoomWatcher onZoom={setZoom} />
          <FitTo shapes={shapes.map((s) => s.points)} token={token + ":" + shapes.length} />
          {shapes.map((s) => (
            <Polyline key={`c-${s.id}`} positions={s.points} pathOptions={{ color: "#fff", weight: 9, opacity: 0.9 }} />
          ))}
          {shapes.map((s) => (
            <Polyline key={s.id} positions={s.points} pathOptions={{ color: s.color, weight: 5, opacity: 0.95 }} />
          ))}
          {stations.map(({ s, colors }) => (
            <CircleMarker
              key={s.station_id}
              center={[s.lat, s.lon]}
              radius={colors.size > 1 ? 6 : 4.5}
              pathOptions={{ color: colors.size > 1 ? "#0f172a" : [...colors][0], weight: 2.5, fillColor: "#fff", fillOpacity: 1 }}
            >
              <Tooltip direction="top" offset={[0, -4]}>{s.name}</Tooltip>
              <Popup>
                <Arrivals station={s} />
              </Popup>
            </CircleMarker>
          ))}
          {vehicles
            .filter((v) => v.lat !== null && v.lon !== null)
            .map((v) => {
              const r = byId[v.route_id];
              const small = r?.kind === "bus" || r?.kind === "silver_line";
              const where = platformName(v.stop_id, v.route_id);
              return (
                <Marker
                  key={`${v.route_id}-${v.vehicle_id}`}
                  position={[v.lat as number, v.lon as number]}
                  icon={vehicleIcon(r?.color ?? "#334155", v.bearing, small, zoom)}
                  zIndexOffset={1000}
                >
                  <Popup>
                    <div className="text-sm">
                      <p className="font-semibold">
                        {r?.name ?? v.route_id}
                        {v.direction_id !== null && r?.directions[v.direction_id] ? ` to ${r.directions[v.direction_id]}` : ""}
                      </p>
                      <p>{where ? `${STATUS[v.current_status ?? ""] ?? "Near"} ${where}` : (v.current_status ?? "").replaceAll("_", " ").toLowerCase()}</p>
                      <p className="text-xs text-slate-500">Vehicle {v.label ?? v.vehicle_id}</p>
                    </div>
                  </Popup>
                </Marker>
              );
            })}
          <LocateMe
            stations={stations.map((x) => x.s)}
            onNearest={(s, d) => setNearest(s ? `Nearest station: ${s.name}, ${Math.round(d / 80)} min walk` : "Location unavailable")}
          />
        </MapContainer>
        <div className="pointer-events-none absolute bottom-3 left-3 z-[1000] max-w-[70%] rounded-xl bg-white/95 px-3 py-2 text-xs shadow-md">
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {selected.slice(0, 8).map((id) => (
              <span key={id} className="flex items-center gap-1">
                <span className="inline-block h-1.5 w-4 rounded" style={{ background: byId[id]?.color ?? "#64748b" }} />
                {byId[id]?.short_name || byId[id]?.name || id}
              </span>
            ))}
          </div>
          <p className="mt-1 text-slate-500">
            <span className="mr-1 inline-block h-2.5 w-2.5 rounded-full border-2 border-slate-700 bg-white align-[-1px]" />station (tap for arrivals) ·
            <span className="mx-1 font-bold">➤</span>vehicle, pointing its way
          </p>
        </div>
      </div>
      <p className="text-xs text-slate-500">
        {vehicles.length} {vehicles.length === 1 ? "vehicle" : "vehicles"} live · updated {updated || "…"} · refreshes every 15 s
        {nearest ? ` · ${nearest}` : ""}
      </p>
    </div>
  );
}
