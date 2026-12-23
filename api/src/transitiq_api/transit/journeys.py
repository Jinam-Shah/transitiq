"""Trip options between two MBTA places, in the shape the app shows (D-037, D-038).

Options: the router's Pareto set (fastest trip for each number of vehicles), plus the same
search without each route the fastest option uses ("take the bus instead of the Red Line"),
ranked with each change costing CHANGE_PENALTY, kept when within ALT_SLACK minutes (or a
quarter of the trip, for long ones), one more
change and ALT_EXTRA_WALK more minutes on foot of the best, at most MAX_OPTIONS. Green Line
branches between the same two stations count as one option.

"Arrive by": the latest departure that still arrives in time, by binary search on the
departure minute, for the best trip and for each alternative.

Walking to the first stop and from the last one (the rider's advanced settings) shift the
search and appear as the first and last legs. Reliability: subway legs get the Leave-By
model's spread (chosen quantile minus median) for that station pair and hour; their sum is
the extra time to leave on days that go badly. Bus, Silver Line and Commuter Rail legs have
no model (no public history) and are shown as scheduled.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from transitiq_api.planner import LOCAL, Conditions, Planner, PlannerError
from transitiq_api.transit.gtfs import MODES, Day, Timetable
from transitiq_api.transit.raptor import WALK_ONLY_MAX, WALK_SPEED, Leg, Network, search
from transitiq_api.transit.stops import Place, metres

MAX_OPTIONS = 5
ALT_SLACK = 20  # minutes (or a quarter of the trip) later than the best, for an alternative
ALT_EXTRA_CHANGES = 1  # ... and at most this many more changes
ALT_EXTRA_WALK = 12  # ... and at most this many more minutes on foot
CHANGE_PENALTY = 240  # seconds: ranking treats each change of vehicle as 4 minutes lost
NEAR_STOP_WALK = 240  # seconds (~250 m): stops this close to the chosen one count too
TRUNK = {"Green-B": "Green", "Green-C": "Green", "Green-D": "Green", "Green-E": "Green"}


@dataclass
class Ends:
    """Where the router starts and ends: the stops of the two places, and a walk between them."""

    access: dict[int, int]
    egress: dict[int, int]
    direct_walk: int | None  # seconds, when the places are close enough to walk

    @classmethod
    def between(cls, net: Network, a: Place, b: Place) -> Ends:
        d = float(metres(a.lat, a.lon, b.lat, b.lon))
        return cls(
            _around(net, a),
            _around(net, b),
            int(d / WALK_SPEED) if d <= WALK_ONLY_MAX else None,
        )


def _around(net: Network, place: Place) -> dict[int, int]:
    """The place's own stops (no walk), plus stops a short walk away: the other side of the
    street, the next corner, a busway beside a station. A rider picking "Main St opp Elm St"
    should not be told there is no bus because the right one stops across the road."""
    out = {s: 0 for s in place.stops}
    for s in place.stops:
        for s2, w in net.footpaths.get(s, ()):
            if w <= NEAR_STOP_WALK and w < out.get(s2, 10**9):
                out[s2] = w
    boardable = set(net.ids.tolist())
    return {s: w for s, w in out.items() if s in boardable}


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


def _signature(day: Day, legs: list[Leg]) -> tuple:
    """Which lines, between which stations: Green B and C from Park Street to Kenmore are one."""
    out = []
    for x in legs:
        if x.kind != "ride":
            continue
        rid = day.route_ids[day.patterns[x.pattern].route] if day.route_ids else str(x.pattern)
        a = day.stations[x.from_stop] if day.stations else x.from_stop
        b = day.stations[x.to_stop] if day.stations else x.to_stop
        out.append((TRUNK.get(rid, rid), a, b))
    return tuple(out)


def _routes(day: Day, legs: list[Leg]) -> list[int]:
    return [day.patterns[x.pattern].route for x in legs if x.kind == "ride"]


def _slack(best: list[Leg]) -> int:
    """How much worse an alternative may be: ALT_SLACK minutes or a quarter of the trip."""
    return max(ALT_SLACK * 60, (best[-1].end - best[0].start) // 4)


def _walk(legs: list[Leg]) -> int:
    return sum(x.end - x.start for x in legs if x.kind == "walk")


def _search(net, day, ends: Ends, depart: int, bans=frozenset()) -> list[list[Leg]]:
    return [_merge_walks(j) for j in search(net, day, ends.access, ends.egress, depart, bans)]


def _lines(day: Day, legs: list[Leg]) -> tuple:
    return tuple(x[0] for x in _signature(day, legs))


def _contains(longer: tuple, shorter: tuple) -> bool:
    """`shorter` is `longer` with some vehicles left out (in the same order)."""
    it = iter(longer)
    return len(longer) > len(shorter) and all(x in it for x in shorter)


def _keep(day: Day, ranked: list[list[Leg]], key_best) -> list[list[Leg]]:
    if not ranked:
        return []
    top = ranked[0]
    changes, walk = len(_signature(day, top)), _walk(top)
    kept: list[list[Leg]] = []
    for j in ranked:
        if not key_best(top, j) or len(_signature(day, j)) > changes + ALT_EXTRA_CHANGES:
            continue
        if _walk(j) > walk + ALT_EXTRA_WALK * 60:
            continue
        # "the same trip plus a bus for one stop" adds nothing a rider would choose
        if any(_contains(_lines(day, j), _lines(day, k)) for k in kept):
            continue
        kept.append(j)
    return kept[:MAX_OPTIONS]


def _unique(day: Day, found: list[list[Leg]], better) -> list[list[Leg]]:
    unique: dict[tuple, list[Leg]] = {}
    for j in found:
        sig = _signature(day, j)
        if sig not in unique or better(j, unique[sig]):
            unique[sig] = j
    return list(unique.values())


def options(net: Network, day: Day, ends: Ends, depart: int) -> list[list[Leg]]:
    """Leave at `depart` (seconds after the day's midnight): earliest arrivals, best first."""
    found = _search(net, day, ends, depart)
    if ends.direct_walk is not None:
        found.append([Leg("walk", depart, depart + ends.direct_walk)])
    rides = [j for j in found if any(leg.kind == "ride" for leg in j)]
    if rides:
        fastest = min(rides, key=lambda j: j[-1].end)
        for route in dict.fromkeys(_routes(day, fastest)):
            found += _search(net, day, ends, depart, frozenset({route}))
    ranked = sorted(
        _unique(day, found, lambda j, k: j[-1].end < k[-1].end),
        key=lambda j: (j[-1].end + CHANGE_PENALTY * len(_signature(day, j)), -j[0].start),
    )
    if not ranked:
        return []
    top = ranked[0]
    slack = _slack(top)
    return _keep(day, ranked, lambda t, j: j[-1].end <= top[-1].end + slack)


def latest(
    net,
    day,
    ends: Ends,
    arrive: int,
    bans=frozenset(),
    lo: int | None = None,
    guess: int | None = None,
) -> list[list[Leg]]:
    """Journeys leaving as late as possible and still arriving by `arrive`.

    Binary search on the departure minute between `lo` (known or assumed early enough) and
    `arrive`; a `guess` of the answer, when given, narrows the search first."""

    def on_time(dep: int) -> list[list[Leg]]:
        return [j for j in _search(net, day, ends, dep, bans) if j[-1].end <= arrive]

    floor = arrive - 3 * 3600
    start = lo if lo is not None and floor <= lo < arrive else floor
    if not on_time(start):
        if start == floor or not on_time(floor):
            return []
        start = floor
    hi = arrive
    if guess is not None and start < guess < hi:
        if on_time(guess):
            start = guess
        else:
            hi = guess
    while hi - start > 60:
        mid = (start + hi) // 2
        if on_time(mid):
            start = mid
        else:
            hi = mid
    return on_time(start)


def options_arriving_by(net: Network, day: Day, ends: Ends, arrive: int) -> list[list[Leg]]:
    """The latest departures that still arrive by `arrive`, best (latest) first."""
    found = latest(net, day, ends, arrive)
    if ends.direct_walk is not None:
        found.append([Leg("walk", arrive - ends.direct_walk, arrive)])
    rides = [j for j in found if any(leg.kind == "ride" for leg in j)]
    if rides:
        top = max(rides, key=lambda j: j[0].start)
        for route in dict.fromkeys(_routes(day, top)):
            found += latest(net, day, ends, arrive, frozenset({route}))
    ranked = sorted(
        _unique(day, found, lambda j, k: j[0].start > k[0].start),
        key=lambda j: (-(j[0].start - CHANGE_PENALTY * len(_signature(day, j))), j[-1].end),
    )
    if not ranked:
        return []
    top = ranked[0]
    slack = _slack(top)
    return _keep(day, ranked, lambda t, j: j[0].start >= top[0].start - slack)


def best_by_arrival(
    net: Network, day: Day, ends: Ends, targets: list[int]
) -> list[list[Leg] | None]:
    """For each arrival time (ascending), the trip leaving latest: "how much time to allow"."""
    out: list[list[Leg] | None] = []
    hint: int | None = None
    previous: int | None = None
    for arrive in targets:
        # leaving a little later than for the previous arrival time is the likely answer
        guess = (
            hint + (arrive - previous) + 300 if hint is not None and previous is not None else None
        )
        found = latest(net, day, ends, arrive, lo=hint, guess=guess)
        previous = arrive
        if ends.direct_walk is not None:
            found.append([Leg("walk", arrive - ends.direct_walk, arrive)])
        if not found:
            out.append(None)
            continue
        best = max(found, key=lambda j: (j[0].start - CHANGE_PENALTY * len(_signature(day, j))))
        out.append(best)
        ride_starts = [j[0].start for j in found if any(leg.kind == "ride" for leg in j)]
        hint = max(ride_starts) if ride_starts else hint
    return out


def _clock(d: date, seconds: int) -> datetime:
    return datetime.combine(d, time(0), tzinfo=LOCAL) + timedelta(seconds=int(seconds))


def describe(
    tt: Timetable,
    day: Day,
    legs: list[Leg],
    origin: Place,
    destination: Place,
    walk_to: int = 0,
    walk_from: int = 0,
    planner: Planner | None = None,
    conditions: Callable[[datetime, str], Conditions] | None = None,
    confidence: float = 0.9,
) -> dict:
    """A journey as the app shows it; walk_to / walk_from are minutes added at either end."""
    d = day.date
    out_legs: list[dict] = []
    extra = 0.0
    checked = 0
    subway_legs = 0

    def place(stop: int | None, fallback: Place | None = None) -> dict:
        if stop is None:
            return _place(fallback) if fallback else {}
        return {
            "name": tt.stop_name[stop],
            "stop_id": tt.stop_id[stop],
            "station_id": tt.station_of(stop),
            "lat": float(tt.stop_lat[stop]),
            "lon": float(tt.stop_lon[stop]),
        }

    if walk_to:
        start = _clock(d, legs[0].start - walk_to * 60)
        out_legs.append(
            {
                "kind": "walk",
                "depart": start.isoformat(timespec="minutes"),
                "arrive": _clock(d, legs[0].start).isoformat(timespec="minutes"),
                "minutes": walk_to,
                "from": {},
                "to": _place(origin),
            }
        )
    only_walk = all(leg.kind == "walk" for leg in legs)
    for leg in legs:
        start, end = _clock(d, leg.start), _clock(d, leg.end)
        if leg.kind == "walk":
            out_legs.append(
                {
                    "kind": "walk",
                    "depart": start.isoformat(timespec="minutes"),
                    "arrive": end.isoformat(timespec="minutes"),
                    "minutes": max(1, round((leg.end - leg.start) / 60)),
                    "from": place(leg.from_stop, origin if only_walk else None),
                    "to": place(leg.to_stop, destination if only_walk else None),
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
            "from": place(leg.from_stop),
            "to": place(leg.to_stop),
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
    if walk_from:
        end = _clock(d, legs[-1].end + walk_from * 60)
        out_legs.append(
            {
                "kind": "walk",
                "depart": _clock(d, legs[-1].end).isoformat(timespec="minutes"),
                "arrive": end.isoformat(timespec="minutes"),
                "minutes": walk_from,
                "from": _place(destination),
                "to": {},
            }
        )

    out_legs = _join_walks(out_legs)
    depart = _clock(d, legs[0].start - walk_to * 60)
    arrive = _clock(d, legs[-1].end + walk_from * 60)
    rides = [x for x in out_legs if x["kind"] == "ride"]
    safe_extra = math.ceil(extra) if checked else 0
    return {
        "depart": depart.isoformat(timespec="minutes"),
        "arrive": arrive.isoformat(timespec="minutes"),
        "minutes": round((arrive - depart).total_seconds() / 60),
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


def _join_walks(legs: list[dict]) -> list[dict]:
    """Walk 5 min to your stop + walk 1 min across the street = walk 6 min to where you board."""
    out: list[dict] = []
    for leg in legs:
        if out and leg["kind"] == "walk" and out[-1]["kind"] == "walk":
            prev = out[-1]
            out[-1] = {
                "kind": "walk",
                "depart": prev["depart"],
                "arrive": leg["arrive"],
                "minutes": prev["minutes"] + leg["minutes"],
                "from": prev["from"] or leg["from"],
                "to": leg["to"] or prev["to"],
            }
        else:
            out.append(leg)
    return out


def _place(p: Place) -> dict:
    return {"name": p.name, "place_id": p.id, "lat": p.lat, "lon": p.lon}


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
