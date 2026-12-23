"""Earliest-arrival trips with walking, by RAPTOR (Delling, Pajor and Werneck, 2012) (D-037).

Round k finds the best arrival at every stop using k vehicles; between rounds, riders may
walk to stops nearby. Each round that reaches the destination earlier than the round before
gives one option, so the answer is the set of trips that are fastest for their number of
vehicles: a direct bus, a train and a bus, ... A walk-only option is added when it is short.

Walking: straight-line distance x 1.25 at 1.3 m/s (about 4.7 km/h along streets). Riders may
walk up to WALK_TO_STOP metres to the first stop and from the last one, and up to
TRANSFER_RADIUS metres between stops when changing; changing at the same stop takes at least
a minute.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from transitiq_api.transit.gtfs import Day, Timetable

WALK_SPEED = 1.3 / 1.25  # straight-line metres per second
WALK_TO_STOP = 1200
MAX_ACCESS_STOPS = 60
TRANSFER_RADIUS = 400
MIN_CHANGE = 60
MAX_ROUNDS = 4
WALK_ONLY_MAX = 2500
INF = 10**9


def metres(lat1, lon1, lat2, lon2):
    """Equirectangular distance: plenty accurate over a metro area."""
    x = np.radians(np.asarray(lon2) - lon1) * math.cos(math.radians(lat1))
    y = np.radians(np.asarray(lat2) - lat1)
    return 6_371_000 * np.sqrt(x * x + y * y)


class Network:
    """Stops riders can board at, with nearby-stop footpaths; built once per timetable."""

    def __init__(self, tt: Timetable):
        self.tt = tt
        boardable = np.array([t == 0 for t in tt.location_type]) & ~np.isnan(tt.stop_lat)
        self.ids = np.nonzero(boardable)[0]
        self.lat = tt.stop_lat[self.ids]
        self.lon = tt.stop_lon[self.ids]
        self.footpaths: dict[int, list[tuple[int, int]]] = {}
        # grid of ~500 m cells so neighbours are found without comparing every pair
        cell = 0.005
        keys = np.stack([np.floor(self.lat / cell), np.floor(self.lon / cell)], axis=1).astype(int)
        grid: dict[tuple[int, int], list[int]] = {}
        for i, (a, b) in enumerate(keys.tolist()):
            grid.setdefault((a, b), []).append(i)
        for i, (a, b) in enumerate(keys.tolist()):
            near = [
                j for da in (-1, 0, 1) for db in (-1, 0, 1) for j in grid.get((a + da, b + db), ())
            ]
            near = np.array([j for j in near if j != i])
            if not len(near):
                continue
            d = metres(self.lat[i], self.lon[i], self.lat[near], self.lon[near])
            ok = d <= TRANSFER_RADIUS
            self.footpaths[int(self.ids[i])] = [
                (int(self.ids[j]), max(MIN_CHANGE, int(dist / WALK_SPEED)))
                for j, dist in zip(near[ok].tolist(), d[ok].tolist(), strict=True)
            ]

    def near(self, lat: float, lon: float, radius: float = WALK_TO_STOP) -> dict[int, int]:
        """Stops within walking distance -> walking seconds (the nearest MAX_ACCESS_STOPS)."""
        d = metres(lat, lon, self.lat, self.lon)
        idx = np.nonzero(d <= radius)[0]
        idx = idx[np.argsort(d[idx])][:MAX_ACCESS_STOPS]
        return {int(self.ids[i]): int(d[i] / WALK_SPEED) for i in idx}


@dataclass
class Leg:
    kind: str  # "walk" or "ride"
    start: int  # seconds since midnight
    end: int
    from_stop: int | None = None
    to_stop: int | None = None
    pattern: int | None = None
    trip_row: int | None = None
    board_pos: int | None = None
    alight_pos: int | None = None


def search(
    net: Network,
    day: Day,
    origin: tuple[float, float],
    destination: tuple[float, float],
    depart: int,
    banned_routes: frozenset[int] = frozenset(),
    max_rounds: int = MAX_ROUNDS,
) -> list[list[Leg]]:
    """Pareto-best journeys (fewer vehicles or earlier arrival) leaving `origin` at `depart`."""
    access = net.near(*origin)
    egress = net.near(*destination)
    out: list[list[Leg]] = []
    direct = float(metres(origin[0], origin[1], destination[0], destination[1]))
    if direct <= WALK_ONLY_MAX:
        w = int(direct / WALK_SPEED)
        out.append([Leg("walk", depart, depart + w)])
    if not access or not egress:
        return out
    labels: list[dict[int, int]] = [{s: depart + w for s, w in access.items()}]
    parents: list[dict[int, tuple]] = [{s: ("access", w) for s, w in access.items()}]
    best: dict[int, int] = dict(labels[0])
    best_target = INF
    marked = set(access)
    patterns = day.patterns
    for k in range(1, max_rounds + 1):
        prev = labels[k - 1]
        cur: dict[int, int] = {}
        par: dict[int, tuple] = {}
        queue: dict[int, int] = {}
        for s in marked:
            for pi, pos in day.stop_patterns.get(s, ()):
                if queue.get(pi, INF) > pos:
                    queue[pi] = pos
        for pi, pos0 in queue.items():
            p = patterns[pi]
            if p.route in banned_routes:
                continue
            stops = p.stops
            trip = -1
            board = -1
            for pos in range(pos0, len(stops)):
                s = int(stops[pos])
                if trip >= 0 and not p.drop[pos]:
                    t = int(p.arr[trip, pos])
                    if t < best.get(s, INF) and t < best_target:
                        cur[s] = t
                        best[s] = t
                        par[s] = ("ride", pi, trip, board, pos)
                ready = prev.get(s)
                if ready is not None and not p.pick[pos]:
                    slack = MIN_CHANGE if k > 1 and parents[k - 1].get(s, ("",))[0] == "ride" else 0
                    if trip < 0 or ready + slack <= int(p.dep[trip, pos]):
                        col = p.dep[:, pos]
                        cand = np.nonzero(col >= ready + slack)[0]
                        if len(cand):
                            c = int(cand[np.argmin(col[cand])])
                            if trip < 0 or col[c] < p.dep[trip, pos]:
                                trip, board = c, pos
        # walk to nearby stops after riding
        # a walk remembers the ride it follows: the stop it starts from may itself be reached
        # sooner on foot, which replaces that stop's own record
        walked: dict[int, int] = {}
        rides = {st: (t, par[st]) for st, t in cur.items()}
        for s, (t, ride) in rides.items():
            for s2, w in net.footpaths.get(s, ()):
                if (
                    t + w < best.get(s2, INF)
                    and t + w < walked.get(s2, INF)
                    and t + w < best_target
                ):
                    walked[s2] = t + w
                    par[s2] = ("walk", s, w, ride, t)
        for s2, t in walked.items():
            cur[s2] = t
            best[s2] = min(best.get(s2, INF), t)
        labels.append(cur)
        parents.append(par)
        marked = set(cur)
        # reached the destination?
        arrive, last = INF, None
        for s, w in egress.items():
            t = cur.get(s)
            if t is not None and t + w < arrive:
                arrive, last = t + w, s
        if last is not None and arrive < best_target:
            best_target = arrive
            out.append(_unwind(day, parents, labels, k, last, egress[last]))
        if not marked:
            break
    return out


def _unwind(day: Day, parents, labels, k: int, stop: int, egress_w: int) -> list[Leg]:
    legs: list[Leg] = []
    t_end = labels[k][stop] + egress_w
    legs.append(Leg("walk", labels[k][stop], t_end, from_stop=stop))
    s = stop
    while k > 0:
        par = parents[k][s]
        if par[0] == "walk":
            _, s0, w, ride, t_ride = par
            legs.append(Leg("walk", t_ride, t_ride + w, from_stop=s0, to_stop=s))
            s, par = s0, ride
        _, pi, trip, board, alight = par
        p = day.patterns[pi]
        legs.append(
            Leg(
                "ride",
                int(p.dep[trip, board]),
                int(p.arr[trip, alight]),
                from_stop=int(p.stops[board]),
                to_stop=s,
                pattern=pi,
                trip_row=trip,
                board_pos=board,
                alight_pos=alight,
            )
        )
        s = int(p.stops[board])
        k -= 1
    _, w = parents[0][s]
    first_ride = legs[-1].start
    legs.append(Leg("walk", first_ride - w, first_ride, to_stop=s))
    legs.reverse()
    return legs
