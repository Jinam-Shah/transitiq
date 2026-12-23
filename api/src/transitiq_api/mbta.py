"""Live MBTA V3 API proxy with caching (D-032).

Clients ask us; we ask the MBTA at most once per key per TTL (cache.TTLCache), so hundreds of
riders watching the same stop cost one upstream call every 20 seconds. Responses are reduced
to the fields the app needs.
"""

from __future__ import annotations

from datetime import datetime

import httpx

from transitiq_api.cache import TTLCache

TTL = {
    "predictions": 20.0,
    "vehicles": 10.0,
    "alerts": 60.0,
    "access": 120.0,
    "routes": 86400.0,  # the network changes a few times a year; a day is plenty fresh
    "network": 86400.0,
}
SUBWAY_ROUTES = ("Red", "Mattapan", "Orange", "Green-B", "Green-C", "Green-D", "Green-E", "Blue")
# route_type in the V3 API: 0 light rail, 1 subway, 2 commuter rail, 3 bus, 4 ferry
ROUTE_TYPES = {0: "light_rail", 1: "subway", 2: "commuter_rail", 3: "bus", 4: "ferry"}
LINE_ROUTES = {
    "Red": ("Red",),
    "Mattapan": ("Mattapan",),
    "Orange": ("Orange",),
    "Blue": ("Blue",),
    "Green": ("Green-B", "Green-C", "Green-D", "Green-E"),
}
# Alert effects that change service; the model's alert features count the same ones (D-027).
DELAY_EFFECTS = {"DELAY"}
# what a rider sees on the status board: worst first
MAJOR_EFFECTS = {"SUSPENSION", "SHUTTLE", "CANCELLATION", "NO_SERVICE"}
STATUS_LEVELS = ("normal", "notice", "delays", "major")
ACCESS_EFFECTS = {"ELEVATOR_CLOSURE", "ESCALATOR_CLOSURE", "ACCESS_ISSUE"}
DISRUPTION_EFFECTS = {
    "SHUTTLE",
    "SUSPENSION",
    "STATION_CLOSURE",
    "STOP_CLOSURE",
    "CANCELLATION",
    "SERVICE_CHANGE",
    "SCHEDULE_CHANGE",
    "DETOUR",
}


class UpstreamError(Exception):
    pass


class MbtaClient:
    def __init__(self, http: httpx.AsyncClient, cache: TTLCache, api_key: str | None, base: str):
        self.http = http
        self.cache = cache
        self.api_key = api_key
        self.base = base.rstrip("/")

    async def _get(self, path: str, params: dict) -> dict:
        headers = {"accept": "application/vnd.api+json"}
        if self.api_key:
            headers["x-api-key"] = self.api_key
        try:
            r = await self.http.get(f"{self.base}{path}", params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise UpstreamError(f"MBTA API unreachable: {exc.__class__.__name__}") from exc
        if r.status_code != 200:
            raise UpstreamError(f"MBTA API returned {r.status_code}")
        return r.json()

    async def predictions(self, stop: str, route: str | None) -> tuple[list[dict], bool]:
        """Next arrivals at a stop or station, soonest first, with each route's name and colour.

        Busy stations have 70-100 predictions (Ashmont: buses on six routes); the V3 sort puts
        predictions without times first, so we take them all, drop those without a time and
        sort here, rather than let a dozen timeless bus rows crowd the trains out."""
        params = {
            "filter[stop]": stop,
            "include": "trip,route",
            "fields[route]": ROUTE_FIELDS,
            "fields[trip]": "headsign",
            "page[limit]": "150",
        }
        if route:
            params["filter[route]"] = route

        async def load():
            body = await self._get("/predictions", params)
            trips, routes = {}, {}
            for i in body.get("included", []):
                if i.get("type") == "trip":
                    trips[i["id"]] = (i.get("attributes") or {}).get("headsign")
                elif i.get("type") == "route":
                    routes[i["id"]] = route_row(i)
            out = []
            for p in body.get("data", []):
                a, rel = p["attributes"], p.get("relationships", {})
                when = a.get("arrival_time") or a.get("departure_time")
                if a.get("schedule_relationship") in ("SKIPPED", "CANCELLED"):
                    continue
                if not when and not a.get("status"):
                    continue
                trip_id = (rel.get("trip", {}).get("data") or {}).get("id")
                route_id = (rel.get("route", {}).get("data") or {}).get("id")
                info = routes.get(route_id) or {}
                direction = a.get("direction_id")
                dirs = info.get("directions") or []
                out.append(
                    {
                        "route_id": route_id,
                        "route_name": info.get("name"),
                        "route_short": info.get("short_name"),
                        "route_kind": info.get("kind"),
                        "route_color": info.get("color"),
                        "route_text_color": info.get("text_color"),
                        "direction_id": direction,
                        "direction_name": dirs[direction]
                        if direction is not None and direction < len(dirs)
                        else None,
                        "headsign": trips.get(trip_id),
                        "arrival_time": a.get("arrival_time"),
                        "departure_time": a.get("departure_time"),
                        "time": when,
                        "status": a.get("status"),
                        "schedule_relationship": a.get("schedule_relationship"),
                        "trip_id": trip_id,
                        "vehicle_id": (rel.get("vehicle", {}).get("data") or {}).get("id"),
                        "stop_id": (rel.get("stop", {}).get("data") or {}).get("id"),
                    }
                )
            out.sort(key=lambda x: (x["time"] is None, x["time"] or ""))
            return out

        return await self.cache.get_or_set(("pred", stop, route), TTL["predictions"], load)

    async def vehicles(self, route: str) -> tuple[list[dict], bool]:
        """`route` may list several routes, "Red,Orange": one upstream call for a whole map."""

        async def load():
            body = await self._get("/vehicles", {"filter[route]": route})
            return [
                {
                    "vehicle_id": v["id"],
                    "route_id": (v.get("relationships", {}).get("route", {}).get("data") or {}).get(
                        "id"
                    ),
                    "label": v["attributes"].get("label"),
                    "direction_id": v["attributes"].get("direction_id"),
                    "lat": v["attributes"].get("latitude"),
                    "lon": v["attributes"].get("longitude"),
                    "bearing": v["attributes"].get("bearing"),
                    "current_status": v["attributes"].get("current_status"),
                    "stop_id": (v.get("relationships", {}).get("stop", {}).get("data") or {}).get(
                        "id"
                    ),
                    "updated_at": v["attributes"].get("updated_at"),
                }
                for v in body.get("data", [])
            ]

        return await self.cache.get_or_set(("veh", route), TTL["vehicles"], load)

    async def alerts(self, routes: tuple[str, ...]) -> tuple[list[dict], bool]:
        async def load():
            body = await self._get("/alerts", {"filter[route]": ",".join(routes)})
            return [
                {
                    "alert_id": a["id"],
                    "effect": a["attributes"].get("effect"),
                    "severity": a["attributes"].get("severity"),
                    "lifecycle": a["attributes"].get("lifecycle"),
                    "header": a["attributes"].get("header"),
                    "active_period": a["attributes"].get("active_period") or [],
                    "routes": _entities(a, "route"),
                    "stops": _entities(a, "stop"),
                }
                for a in body.get("data", [])
            ]

        return await self.cache.get_or_set(("alerts", routes), TTL["alerts"], load)

    async def access_alerts(self) -> tuple[list[dict], bool]:
        """Elevator, escalator and access alerts at every station (one call, cached 2 min)."""

        async def load():
            body = await self._get("/alerts", {"filter[activity]": "USING_WHEELCHAIR"})
            return [
                {
                    "alert_id": a["id"],
                    "effect": a["attributes"].get("effect"),
                    "header": a["attributes"].get("header"),
                    "active_period": a["attributes"].get("active_period") or [],
                    "stops": _entities(a, "stop"),
                }
                for a in body.get("data", [])
                if a["attributes"].get("effect") in ACCESS_EFFECTS
            ]

        return await self.cache.get_or_set(("access",), TTL["access"], load)

    async def routes(self) -> tuple[list[dict], bool]:
        """Every route: subway, Green branches, Silver Line, buses, Commuter Rail, ferries."""

        async def load():
            body = await self._get(
                "/routes",
                {
                    "fields[route]": ROUTE_FIELDS,
                },
            )
            out = [route_row(r) for r in body.get("data", [])]
            return sorted(out, key=lambda r: (r["sort_order"] or 0, r["route_id"]))

        return await self.cache.get_or_set(("routes",), TTL["routes"], load)

    async def station_routes(self, station: str) -> tuple[list[dict], bool]:
        """Every route serving a station: subway, Silver Line, Commuter Rail, buses (a day)."""

        async def load():
            body = await self._get(
                "/routes", {"filter[stop]": station, "fields[route]": ROUTE_FIELDS}
            )
            rows = [route_row(r) for r in body.get("data", [])]
            return sorted(rows, key=lambda r: (r["sort_order"] or 0, r["route_id"]))

        return await self.cache.get_or_set(("station_routes", station), TTL["routes"], load)

    async def network(self, route: str) -> tuple[dict, bool]:
        """Track shapes and ordered stations of a route's main patterns (cached a day).

        Canonical patterns where the MBTA marks them (rail: Red to Ashmont and to Braintree);
        buses have none, so their most typical patterns (typicality 1) are used instead."""

        async def load():
            params = {
                "filter[route]": route,
                "include": "representative_trip.shape,representative_trip.stops.parent_station",
                "fields[stop]": "name,latitude,longitude,wheelchair_boarding",
                "fields[trip]": "headsign,direction_id",
            }
            body = await self._get("/route_patterns", {**params, "filter[canonical]": "true"})
            if not body.get("data"):  # no typicality filter upstream: keep the most typical
                body = await self._get("/route_patterns", params)
                data = [d for d in body.get("data") or [] if _pattern_route(d) == route]
                if data:
                    best = min(int(d["attributes"].get("typicality") or 9) for d in data)
                    body["data"] = [
                        d for d in data if int(d["attributes"].get("typicality") or 9) == best
                    ]
            return parse_network(route, body)

        return await self.cache.get_or_set(("network", route), TTL["network"], load)


ROUTE_FIELDS = "short_name,long_name,color,text_color,type,sort_order,direction_destinations"


def route_row(r: dict) -> dict:
    """A V3 route resource, reduced to what the app shows."""
    a = r.get("attributes") or {}
    silver = (a.get("long_name") or "").startswith("Silver Line") or (
        a.get("short_name") or ""
    ).startswith("SL")
    return {
        "route_id": r["id"],
        "short_name": a.get("short_name") or None,
        "long_name": a.get("long_name") or None,
        "name": route_label(r["id"], a),
        "kind": "silver_line" if silver else ROUTE_TYPES.get(a.get("type"), "other"),
        "color": "#" + (a.get("color") or "888888"),
        "text_color": "#" + (a.get("text_color") or "FFFFFF"),
        "directions": a.get("direction_destinations") or [],
        "sort_order": a.get("sort_order"),
    }


def route_label(route_id: str, a: dict) -> str:
    """What riders call it: "Green Line E", "Red Line", "SL1", "Route 39", "Fitchburg Line"."""
    short, long_ = a.get("short_name") or "", a.get("long_name") or ""
    if a.get("type") == 3:
        if short.startswith("SL") or long_.startswith("Silver Line"):
            return short or long_
        return f"Route {short}" if short else long_
    return long_ or short or route_id


def decode_polyline(encoded: str) -> list[list[float]]:
    """Google's encoded polyline format, which the V3 API uses for shapes."""
    points, index, lat, lon = [], 0, 0, 0
    while index < len(encoded):
        for coord in range(2):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if coord == 0:
                lat += delta
            else:
                lon += delta
        points.append([round(lat / 1e5, 5), round(lon / 1e5, 5)])
    return points


def parse_network(route: str, body: dict) -> dict:
    included = {(i["type"], i["id"]): i for i in body.get("included", [])}
    patterns, stations, platforms = [], {}, {}
    for pat in sorted(body.get("data", []), key=lambda p: p["attributes"].get("sort_order") or 0):
        trip_ref = (pat.get("relationships", {}).get("representative_trip", {}).get("data")) or {}
        trip = included.get(("trip", trip_ref.get("id")))
        if trip is None:
            continue
        rel = trip.get("relationships", {})
        shape = included.get(("shape", (rel.get("shape", {}).get("data") or {}).get("id")))
        stop_ids = []
        for ref in (rel.get("stops", {}).get("data")) or []:
            stop = included.get(("stop", ref["id"]))
            if stop is None:
                continue
            parent = (stop.get("relationships", {}).get("parent_station", {}).get("data")) or {}
            node = included.get(("stop", parent.get("id"))) or stop
            sid = node["id"]
            platforms[stop["id"]] = sid  # vehicles report the platform; riders know the station
            if sid not in stations:
                na = node["attributes"]
                stations[sid] = {
                    "station_id": sid,
                    "name": na.get("name"),
                    "lat": na.get("latitude"),
                    "lon": na.get("longitude"),
                    "wheelchair": na.get("wheelchair_boarding") == 1,
                }
            if not stop_ids or stop_ids[-1] != sid:
                stop_ids.append(sid)
        patterns.append(
            {
                "pattern_id": pat["id"],
                "name": pat["attributes"].get("name"),
                "direction_id": pat["attributes"].get("direction_id"),
                "headsign": trip["attributes"].get("headsign"),
                "stops": stop_ids,
                "shape": decode_polyline(shape["attributes"]["polyline"]) if shape else [],
            }
        )
    return {
        "route_id": route,
        "patterns": patterns,
        "stations": list(stations.values()),
        "platforms": platforms,
    }


def active_now(alerts: list[dict], at: datetime) -> list[dict]:
    return [a for a in alerts if any(_active(p, at) for p in a.get("active_period") or [{}])]


def line_status(alerts: list[dict], at: datetime, routes=SUBWAY_ROUTES) -> list[dict]:
    """One row per route for the home screen, worst alert first.

    major   no trains on part of the line (suspension, shuttle buses)
    delays  trains running late
    notice  the line runs, but something changed: a closed station, a detour, a new schedule
    """
    out = []
    for route in routes:
        mine = [a for a in active_now(alerts, at) if route in (a.get("routes") or [])]
        rank = max((_rank(a) for a in mine), default=0)
        level = STATUS_LEVELS[rank]
        headlines = [
            a["header"]
            for a in sorted(mine, key=lambda a: (-_rank(a), -int(a.get("severity") or 0)))
            if a.get("effect") in DELAY_EFFECTS | DISRUPTION_EFFECTS | MAJOR_EFFECTS
            and a.get("header")
        ]
        out.append({"route_id": route, "status": level, "headlines": headlines[:3]})
    return out


def _pattern_route(pattern: dict) -> str | None:
    """filter[route] also returns interlined routes' patterns (39 brings 21, 32, 38...)."""
    return ((pattern.get("relationships", {}).get("route") or {}).get("data") or {}).get("id")


def _rank(a: dict) -> int:
    e = a.get("effect")
    if e in MAJOR_EFFECTS:
        return 3
    if e in DELAY_EFFECTS:
        return 2
    return 1 if e in DISRUPTION_EFFECTS else 0  # a closed station, a detour: worth knowing


def _entities(alert: dict, key: str) -> list[str]:
    seen: list[str] = []
    for e in alert["attributes"].get("informed_entity") or []:
        v = e.get(key)
        if v and v not in seen:
            seen.append(v)
    return seen


def alert_features(alerts: list[dict], at: datetime) -> dict:
    """Counts of service alerts active at `at` (same definitions as the training features)."""
    delay = disruption = max_sev = 0
    for a in alerts:
        effect = a.get("effect")
        if effect not in DELAY_EFFECTS | DISRUPTION_EFFECTS:
            continue
        if not any(_active(p, at) for p in a.get("active_period") or [{}]):
            continue
        if effect in DELAY_EFFECTS:
            delay += 1
        else:
            disruption += 1
        max_sev = max(max_sev, int(a.get("severity") or 0))
    return {"delay_alerts": delay, "disruption_alerts": disruption, "alert_max_severity": max_sev}


def _active(period: dict, at: datetime) -> bool:
    start = _ts(period.get("start"))
    end = _ts(period.get("end"))
    return (start is None or start <= at) and (end is None or at < end)


def _ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
