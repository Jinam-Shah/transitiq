"""Door-to-door options from the router, in the shape the app shows (D-037).

Options: the router's Pareto set (fastest trip for each number of vehicles), plus the same
search without each route the fastest option uses ("take the bus instead of the Red Line"),
kept when they arrive within ALT_SLACK minutes of the best, best first, at most MAX_OPTIONS.

"Arrive by": the latest departure that still arrives in time, by binary search on the
departure minute (the router takes ~50 ms, so a dozen searches cost well under a second).

Reliability: subway legs are timed by the schedule here, like a maps app; where the Leave-By
model knows the station pair, each subway leg also gets its spread (model p-confidence minus
median), and their sum is the extra time to leave on days that go badly. Bus and Commuter Rail
legs have no model (no public history) and say so.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

from transitiq_api.planner import LOCAL, Conditions, Planner, PlannerError
from transitiq_api.transit.gtfs import MODES, Day, Timetable
from transitiq_api.transit.raptor import Leg, Network, search

MAX_OPTIONS = 5
ALT_SLACK = 20  # minutes later than the best that an alternative may arrive
ALT_EXTRA_CHANGES = 1  # ... and at most this many more changes
ALT_EXTRA_WALK = 12  # ... and at most this many more minutes on foot
TRUNK = {"Green-B": "Green", "Green-C": "Green", "Green-D": "Green", "Green-E": "Green"}


def _merge_walks(legs: list[Leg]) -> list[Leg]:
    out: list[Leg] = []
    for leg in legs:
        if leg.kind == "walk" and leg.end - leg.start <= 0 and len(legs) > 1:
            continue
        if out and leg.kind == "walk" and out[-1].kind == "walk":
            out[-1] = Leg("walk", out[-1].start, leg.end, out[-1].from_stop, leg.to_stop)
        else:
            out.append(leg)
    return out


CHANGE_PENALTY = 240  # seconds: ranking treats each change of vehicle as 4 minutes lost


def _signature(day: Day, legs: list[Leg]) -> tuple:
    """Which lines, between which stations: Green B and C from Park Street to Kenmore are one."""
    out = []
    for x in legs:
        if x.kind != "ride":
            continue
        rid = day.route_ids[day.patterns[x.pattern].route] if day.route_ids else str(x.pattern)
        out.append(
            (
                TRUNK.get(rid, rid),
                day.stations[x.from_stop] if day.stations else x.from_stop,
                day.stations[x.to_stop] if day.stations else x.to_stop,
            )
        )
    return tuple(out)


def _routes(day: Day, legs: list[Leg]) -> list[int]:
    return [day.patterns[x.pattern].route for x in legs if x.kind == "ride"]


def options(
    net: Network,
    day: Day,
    origin: tuple[float, float],
    destination: tuple[float, float],
    depart: int,
) -> list[list[Leg]]:
    found = [_merge_walks(j) for j in search(net, day, origin, destination, depart)]
    rides = [j for j in found if any(leg.kind == "ride" for leg in j)]
    if rides:
        fastest = min(rides, key=lambda j: j[-1].end)
        for route in dict.fromkeys(_routes(day, fastest)):
            alts = search(net, day, origin, destination, depart, banned_routes=frozenset({route}))
            found += [_merge_walks(j) for j in alts]
    unique: dict[tuple, list[Leg]] = {}
    for j in found:
        sig = _signature(day, j)
        if sig not in unique or j[-1].end < unique[sig][-1].end:
            unique[sig] = j
    ranked = sorted(
        unique.values(), key=lambda j: (j[-1].end, len(_signature(day, j)), -j[0].start)
    )
    if not ranked:
        return []
    top = ranked[0]
    best, changes, walk = top[-1].end, len(_signature(day, top)), _walk(top)
    kept = [
        j
        for j in ranked
        if j[-1].end <= best + ALT_SLACK * 60
        and len(_signature(day, j)) <= changes + ALT_EXTRA_CHANGES
        and _walk(j) <= walk + ALT_EXTRA_WALK * 60
    ]
    return kept[:MAX_OPTIONS]


def _walk(legs: list[Leg]) -> int:
    return sum(x.end - x.start for x in legs if x.kind == "walk")


def options_arriving_by(
    net: Network, day: Day, origin, destination, arrive: int
) -> list[list[Leg]]:
    """The latest departures that still arrive by `arrive`, best (latest) first.

    For the best trip and for each alternative (the search without one of the best trip's
    routes), a binary search finds the latest departure minute that arrives in time."""

    def latest(bans: frozenset) -> list[list[Leg]]:
        def on_time(dep: int) -> list[list[Leg]]:
            js = search(net, day, origin, destination, dep, banned_routes=bans)
            return [_merge_walks(j) for j in js if j[-1].end <= arrive]

        lo, hi = arrive - 3 * 3600, arrive
        if not on_time(lo):
            return []
        while hi - lo > 60:
            mid = (lo + hi) // 2
            if on_time(mid):
                lo = mid
            else:
                hi = mid
        return on_time(lo)

    found = latest(frozenset())
    rides = [j for j in found if any(leg.kind == "ride" for leg in j)]
    if rides:
        top = max(rides, key=lambda j: j[0].start)
        for route in dict.fromkeys(_routes(day, top)):
            found += latest(frozenset({route}))
    unique: dict[tuple, list[Leg]] = {}
    for j in found:
        sig = _signature(day, j)
        if sig not in unique or j[0].start > unique[sig][0].start:
            unique[sig] = j
    ranked = sorted(
        unique.values(),
        key=lambda j: (-(j[0].start - CHANGE_PENALTY * len(_signature(day, j))), j[-1].end),
    )
    if not ranked:
        return []
    top = ranked[0]
    first, changes, walk = top[0].start, len(_signature(day, top)), _walk(top)
    kept = [
        j
        for j in ranked
        if j[0].start >= first - ALT_SLACK * 60
        and len(_signature(day, j)) <= changes + ALT_EXTRA_CHANGES
        and _walk(j) <= walk + ALT_EXTRA_WALK * 60
    ]
    return kept[:MAX_OPTIONS]


def _clock(d: date, seconds: int) -> datetime:
    return datetime.combine(d, time(0), tzinfo=LOCAL) + timedelta(seconds=int(seconds))


def describe(
    tt: Timetable,
    day: Day,
    legs: list[Leg],
    origin: dict,
    destination: dict,
    planner: Planner | None = None,
    conditions: Callable[[datetime, str], Conditions] | None = None,
    confidence: float = 0.9,
) -> dict:
    d = day.date
    out_legs = []
    extra = 0.0
    checked = 0
    subway_legs = 0

    def place(stop: int | None, fallback: dict) -> dict:
        if stop is None:
            return fallback
        return {
            "name": tt.stop_name[stop],
            "stop_id": tt.stop_id[stop],
            "station_id": tt.station_of(stop),
            "lat": float(tt.stop_lat[stop]),
            "lon": float(tt.stop_lon[stop]),
        }

    for i, leg in enumerate(legs):
        start, end = _clock(d, leg.start), _clock(d, leg.end)
        if leg.kind == "walk":
            out_legs.append(
                {
                    "kind": "walk",
                    "depart": start.isoformat(timespec="minutes"),
                    "arrive": end.isoformat(timespec="minutes"),
                    "minutes": max(1, round((leg.end - leg.start) / 60)),
                    "from": place(leg.from_stop, origin if i == 0 else {}),
                    "to": place(leg.to_stop, destination if i == len(legs) - 1 else {}),
                }
            )
            continue
        p = day.patterns[leg.pattern]
        r = tt.routes[p.route]
        mode = MODES.get(r["type"], "other")
        if r["short_name"] and r["short_name"].startswith("SL"):
            mode = "silver_line"
        stops_between = p.stops[leg.board_pos : leg.alight_pos + 1].tolist()
        ride = {
            "kind": "ride",
            "mode": mode,
            "route_id": r["route_id"],
            "route_short": r["short_name"],
            "route_name": r["long_name"],
            "color": r["color"],
            "text_color": r["text_color"],
            "headsign": tt.trip_headsign[p.trips[leg.trip_row]] or p.headsign,
            "direction_id": p.direction,
            "depart": start.isoformat(timespec="minutes"),
            "arrive": end.isoformat(timespec="minutes"),
            "minutes": round((leg.end - leg.start) / 60),
            "stops": len(stops_between) - 1,
            "from": place(leg.from_stop, {}),
            "to": place(leg.to_stop, {}),
            "path": [[float(tt.stop_lat[s]), float(tt.stop_lon[s])] for s in stops_between],
            "reliability": None,
        }
        if mode in ("subway", "light_rail"):
            subway_legs += 1
            spread = _subway_spread(
                planner, conditions, confidence, r["route_id"], p.direction, ride, start
            )
            if spread is not None:
                checked += 1
                extra += spread
                ride["reliability"] = {"extra_minutes": round(spread, 1)}
        out_legs.append(ride)

    depart, arrive = _clock(d, legs[0].start), _clock(d, legs[-1].end)
    rides = [x for x in out_legs if x["kind"] == "ride"]
    safe_extra = math.ceil(extra) if checked else 0
    return {
        "depart": depart.isoformat(timespec="minutes"),
        "arrive": arrive.isoformat(timespec="minutes"),
        "minutes": round((legs[-1].end - legs[0].start) / 60),
        "walk_minutes": sum(x["minutes"] for x in out_legs if x["kind"] == "walk"),
        "transfers": max(0, len(rides) - 1),
        "modes": sorted({x["mode"] for x in rides}),
        "legs": out_legs,
        "reliability": {
            "subway_legs": subway_legs,
            "subway_legs_checked": checked,
            "extra_minutes": safe_extra,
            "safe_depart": (depart - timedelta(minutes=safe_extra)).isoformat(timespec="minutes"),
            "confidence": confidence,
        },
    }


def _subway_spread(planner, conditions, confidence, route_id, direction, ride, at) -> float | None:
    """Minutes between the model's chosen quantile and its median for this subway leg."""
    if planner is None or conditions is None:
        return None
    line = TRUNK.get(route_id, route_id)
    o, d = ride["from"]["station_id"], ride["to"]["station_id"]
    try:
        c = conditions(at, line)
        row = planner.feature_row(line, direction, o, d, at, c)
        q = planner.journey_quantiles([row])[0]
    except (PlannerError, KeyError, ValueError):
        return None
    j = planner.quantiles.index(confidence) if confidence in planner.quantiles else 2
    return max(0.0, float(q[j] - q[0]) / 60)
