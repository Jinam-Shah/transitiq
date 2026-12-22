"""Live MBTA V3 API proxy with caching (D-032).

Clients ask us; we ask the MBTA at most once per key per TTL (cache.TTLCache), so hundreds of
riders watching the same stop cost one upstream call every 20 seconds. Responses are reduced
to the fields the app needs.
"""

from __future__ import annotations

from datetime import datetime

import httpx

from transitiq_api.cache import TTLCache

TTL = {"predictions": 20.0, "vehicles": 10.0, "alerts": 60.0}
LINE_ROUTES = {
    "Red": ("Red",),
    "Mattapan": ("Mattapan",),
    "Orange": ("Orange",),
    "Blue": ("Blue",),
    "Green": ("Green-B", "Green-C", "Green-D", "Green-E"),
}
# Alert effects that change service; the model's alert features count the same ones (D-027).
DELAY_EFFECTS = {"DELAY"}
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
        params = {
            "filter[stop]": stop,
            "include": "trip",
            "sort": "arrival_time",
            "page[limit]": "12",
        }
        if route:
            params["filter[route]"] = route

        async def load():
            body = await self._get("/predictions", params)
            trips = {
                t["id"]: t["attributes"].get("headsign")
                for t in body.get("included", [])
                if t.get("type") == "trip"
            }
            out = []
            for p in body.get("data", []):
                a, rel = p["attributes"], p.get("relationships", {})
                trip_id = (rel.get("trip", {}).get("data") or {}).get("id")
                out.append(
                    {
                        "route_id": (rel.get("route", {}).get("data") or {}).get("id"),
                        "direction_id": a.get("direction_id"),
                        "headsign": trips.get(trip_id),
                        "arrival_time": a.get("arrival_time"),
                        "departure_time": a.get("departure_time"),
                        "status": a.get("status"),
                        "schedule_relationship": a.get("schedule_relationship"),
                        "trip_id": trip_id,
                        "vehicle_id": (rel.get("vehicle", {}).get("data") or {}).get("id"),
                    }
                )
            return out

        return await self.cache.get_or_set(("pred", stop, route), TTL["predictions"], load)

    async def vehicles(self, route: str) -> tuple[list[dict], bool]:
        async def load():
            body = await self._get("/vehicles", {"filter[route]": route})
            return [
                {
                    "vehicle_id": v["id"],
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
                }
                for a in body.get("data", [])
            ]

        return await self.cache.get_or_set(("alerts", routes), TTL["alerts"], load)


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
