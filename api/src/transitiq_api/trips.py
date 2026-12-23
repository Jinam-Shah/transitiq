"""Trips with transfers: LMA -> Park Street (Green E) -> Alewife (Red) (D-035).

Path: a shortest-path search over the station pairs the model knows. States are "about to
board line L at station S" and "just got off line L at S"; a ride goes from boarding to alighting
on one line (only pairs seen in the training rows), and a transfer goes back to boarding at the
same station, on any line there, including the same one: Heath Street to Riverside is E to
Kenmore, then D, and Ashmont to Braintree changes Red trains at JFK/UMass. Ride cost is the
median scheduled ride plus half the scheduled headway (the expected wait); a transfer adds
TRANSFER_MINUTES, so a direct ride always beats getting off and back on the same line. Where a
pair shows up under both direction ids (a handful of mislabelled trips), the graph keeps the
direction most riders took.

Rides: consecutive pieces on the same line in the same direction are one ride (you stay on the
train). That happens when the training rows lack the exact pair (Park Street to Ashmont on few
days of data): the ride is pieced together from shorter pairs, each with its own wait, so its
time is slightly overstated, never understated. Only changes of train count toward MAX_LEGS.

Times: planned backwards from the arrival deadline. The last leg is solved like a direct trip;
its platform time minus the transfer time is the deadline of the leg before, and so on. Each
leg uses the chosen quantile, so the whole trip is at least that reliable (the sum of 90%
quantiles is never less than the 90% quantile of the sum); door-to-door "typical" adds the
legs' medians and "bad day" their 95% values.
"""

from __future__ import annotations

import heapq
import math
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

import numpy as np
from transitiq_pipelines.ml import evaluate as ev

from transitiq_api.planner import LOCAL, Conditions, Planner, PlannerError, clock

TRANSFER_MINUTES = 3.0  # walking between platforms at Park Street, Downtown Crossing, ...
MAX_LEGS = 4  # rides; Mattapan to Wonderland needs four


def build_graph(planner: Planner) -> dict:
    """{(station, line) -> [(cost_s, destination, direction)]} plus lines per station."""
    prof = planner.profile
    med = prof.groupby(["line", "direction_id", "origin", "destination"], as_index=False).agg(
        ride=("sched_ride_s", "median"),
        headway=("sched_headway_s", "median"),
        riders=("riders", "sum"),
    )
    # one direction per (line, origin, destination): the one most riders took
    med = med.sort_values("riders", ascending=False).drop_duplicates(
        ["line", "origin", "destination"]
    )
    rides: dict[tuple, list] = defaultdict(list)
    lines_at: dict[str, set] = defaultdict(set)
    for r in med.itertuples():
        ride = r.ride if not math.isnan(r.ride) else 900.0
        wait = r.headway / 2 if not math.isnan(r.headway) else 300.0
        rides[(r.origin, r.line)].append((ride + wait, r.destination, int(r.direction_id)))
        lines_at[r.origin].add(r.line)
        lines_at[r.destination].add(r.line)
    return {"rides": rides, "lines_at": lines_at}


def _rides(legs) -> int:
    """Number of trains taken: same line and direction in a row is one train."""
    n, last = 0, None
    for line, direction, _a, _b in legs:
        if (line, direction) != last:
            n += 1
        last = (line, direction)
    return n


def find_path(
    graph: dict,
    origin: str,
    destination: str,
    banned_lines: frozenset = frozenset(),
    banned_changes: frozenset = frozenset(),
) -> list[tuple[str, int, str, str]]:
    """Pieces [(line, direction, from, to)] of the cheapest path, or PlannerError.

    `banned_lines` and `banned_changes` (stations where you may not change trains) are how
    alternatives are found: the best path without its line, or without its change station."""
    if origin == destination:
        raise PlannerError("origin and destination are the same station")
    lines_at = graph["lines_at"]
    if origin not in lines_at or destination not in lines_at:
        raise PlannerError("the planner covers subway stations; one of these is not one of them")
    queue = [
        (0.0, 0, ("board", origin, line), ())
        for line in lines_at[origin]
        if line not in banned_lines
    ]
    heapq.heapify(queue)
    best: dict = {}
    counter = 0
    while queue:
        cost, _, state, legs = heapq.heappop(queue)
        if state in best:
            continue
        best[state] = cost
        kind, station, line = state
        if kind == "alight":
            if station == destination:
                return list(legs)
            if station in banned_changes:
                continue
            for other in lines_at[station]:
                counter += 1
                heapq.heappush(
                    queue,
                    (cost + TRANSFER_MINUTES * 60, counter, ("board", station, other), legs),
                )
            continue
        if line in banned_lines:
            continue
        for ride_cost, to, direction in graph["rides"].get((station, line), ()):
            nxt = ("alight", to, line)
            new = (*legs, (line, direction, station, to))
            if nxt in best or _rides(new) > MAX_LEGS:
                continue
            counter += 1
            heapq.heappush(queue, (cost + ride_cost, counter, nxt, new))
    raise PlannerError(f"no subway path from {origin} to {destination} in the model")


def group_rides(pieces: list[tuple[str, int, str, str]]) -> list[list[tuple[str, int, str, str]]]:
    rides: list[list] = []
    for piece in pieces:
        if rides and rides[-1][-1][:2] == piece[:2]:
            rides[-1].append(piece)
        else:
            rides.append([piece])
    return rides


TripConditions = Callable[[datetime, str], Conditions]


def plan_trip(
    planner: Planner,
    origin: str,
    destination: str,
    arrive_by: datetime,
    conditions: TripConditions,
    confidence: float = 0.9,
    walk_to_minutes: float = 0.0,
    walk_from_minutes: float = 0.0,
    path: list[tuple[str, int, str, str]] | None = None,
) -> dict:
    if confidence not in planner.quantiles:
        raise PlannerError(f"confidence must be one of {list(planner.quantiles)}")
    if arrive_by.tzinfo is None:
        arrive_by = arrive_by.replace(tzinfo=LOCAL)
    rides = group_rides(path or find_path(_graph(planner), origin, destination))
    j = planner.quantiles.index(confidence)

    deadline = arrive_by - timedelta(minutes=walk_from_minutes)
    sched_deadline: datetime | None = deadline
    solved = []  # per ride: (line, direction, pieces, board_t, deadline, q_sum, rows, c)
    for ride in reversed(rides):
        line, direction = ride[0][:2]
        ride_deadline = deadline
        q_sum, rows, c = None, [], None
        for _line, _dir, a, b in reversed(ride):  # stay on the train: no transfer time
            t, q, row, c = planner.solve_leg(line, direction, a, b, deadline, conditions, j)
            q_sum = q if q_sum is None else q_sum + q
            rows.append(row)
            deadline = t
            if sched_deadline is not None:  # the timetable's answer, chained the same way
                base = ev.schedule_baseline(
                    np.array([row["sched_ride_s"]]),
                    np.array([row["sched_headway_s"]]),
                    planner.quantiles,
                )[0]
                sched_deadline = (
                    None
                    if math.isnan(base[j])
                    else sched_deadline - timedelta(seconds=float(base[j]))
                )
        solved.append((line, direction, ride, deadline, ride_deadline, q_sum, rows, c))
        deadline -= timedelta(minutes=TRANSFER_MINUTES)
        if sched_deadline is not None:
            sched_deadline -= timedelta(minutes=TRANSFER_MINUTES)
    solved.reverse()
    first_t = solved[0][3]
    leave = first_t - timedelta(minutes=walk_to_minutes)
    transfers = len(solved) - 1
    fixed = walk_to_minutes + walk_from_minutes + transfers * TRANSFER_MINUTES
    p50 = sum(float(s[5][0]) for s in solved) / 60
    p95 = sum(float(s[5][-1]) for s in solved) / 60
    typical, bad = round(p50 + fixed), round(p95 + fixed)

    schedule = {"leave_by": None, "extra_buffer_minutes": None}
    if sched_deadline is not None:
        sched_leave = (
            sched_deadline
            + timedelta(minutes=TRANSFER_MINUTES)
            - timedelta(minutes=walk_to_minutes)
        )
        schedule = {
            "leave_by": sched_leave.astimezone(LOCAL).isoformat(timespec="minutes"),
            "extra_buffer_minutes": round((sched_leave - leave).total_seconds() / 60, 1),
        }

    out_legs = []
    for line, direction, pieces, t, dl, q, rows, _c in solved:
        routes = None
        for _l, _d, a, b in pieces:  # branches that serve every piece of the ride
            r = planner.pair_routes.get((line, direction, a, b), [])
            if r:
                routes = r if routes is None else [x for x in routes if x in r]
        rides_s = [row["sched_ride_s"] for row in rows]
        out_legs.append(
            {
                "line": line,
                "routes": routes or [],
                "direction_id": direction,
                "origin": pieces[0][2],
                "destination": pieces[-1][3],
                "board_by": t.astimezone(LOCAL).isoformat(timespec="minutes"),
                "arrive_by": dl.astimezone(LOCAL).isoformat(timespec="minutes"),
                "journey_minutes": {
                    f"p{round(qq * 100)}": round(float(v) / 60, 1)
                    for qq, v in zip(planner.quantiles, q, strict=True)
                },
                "scheduled_ride_minutes": _round_min(
                    float("nan") if any(_isnan(x) for x in rides_s) else sum(rides_s)
                ),
                "scheduled_headway_minutes": _round_min(rows[-1]["sched_headway_s"]),
                "pieced_from": len(pieces),
            }
        )
    c0 = solved[0][7]
    local_leave, local_arrive = leave.astimezone(LOCAL), arrive_by.astimezone(LOCAL)
    share = round(confidence * 100)
    return {
        "origin": origin,
        "destination": destination,
        "arrive_by": local_arrive.isoformat(),
        "confidence": confidence,
        "leave_by": local_leave.isoformat(timespec="minutes"),
        "legs": out_legs,
        "transfers": transfers,
        "transfer_minutes": TRANSFER_MINUTES,
        "door_to_door_minutes": {"typical": typical, "bad_day": bad},
        "schedule": schedule,
        "conditions": {
            "day_type": c0.day_type,
            "weather": "forecast" if c0.weather else "unavailable",
            "recent_delays": "typical for this line and hour",
        },
        "summary": (
            f"Leave by {clock(local_leave)} to arrive by {clock(local_arrive)} on "
            f"{'at least ' if transfers or len(rides) < sum(map(len, rides)) else ''}{share}% "
            f"of days like this one. Typical trip {typical} min. Bad days {bad} min."
        ),
        "model_run": planner.run,
    }


def _graph(planner: Planner) -> dict:
    if planner._graph is None:
        planner._graph = build_graph(planner)
    return planner._graph


def plan_departing(
    planner: Planner,
    origin: str,
    destination: str,
    depart_at: datetime,
    conditions: TripConditions,
    confidence: float = 0.9,
    walk_to_minutes: float = 0.0,
    walk_from_minutes: float = 0.0,
    path: list[tuple[str, int, str, str]] | None = None,
) -> dict:
    """ "Leave now" / "leave at": the earliest arrival whose leave-by time is not before you go.

    Plans backwards from a guessed arrival and moves the guess by how far the leave-by time
    missed; three or four plans settle within a minute."""
    if depart_at.tzinfo is None:
        depart_at = depart_at.replace(tzinfo=LOCAL)
    depart_at = depart_at.replace(second=0, microsecond=0)
    path = path or find_path(_graph(planner), origin, destination)
    arrive = depart_at + timedelta(minutes=45)
    best = None
    for _ in range(6):
        r = plan_trip(
            planner,
            origin,
            destination,
            arrive,
            conditions,
            confidence,
            walk_to_minutes,
            walk_from_minutes,
            path=path,
        )
        slack = (datetime.fromisoformat(r["leave_by"]) - depart_at).total_seconds() / 60
        if slack >= 0 and (best is None or r["arrive_by"] < best["arrive_by"]):
            best = r
        if 0 <= slack <= 1:
            break
        arrive -= timedelta(minutes=round(slack) if slack > 1 else min(round(slack), -1))
    if best is None:  # never quite caught up: the last plan, a minute later
        best = r
    best["depart_at"] = depart_at.astimezone(LOCAL).isoformat(timespec="minutes")
    return best


def _signature(path) -> tuple:
    return tuple((r[0][0], r[0][1], r[0][2], r[-1][3]) for r in group_rides(path))


def plan_options(
    planner: Planner,
    origin: str,
    destination: str,
    when: datetime,
    conditions: TripConditions,
    mode: str = "arrive",
    confidence: float = 0.9,
    walk_to_minutes: float = 0.0,
    walk_from_minutes: float = 0.0,
    max_options: int = 3,
) -> list[dict]:
    """Up to `max_options` different ways to make the trip, best first (like a maps app).

    Alternatives: the best path without each of its change stations, and without each of its
    lines. "Best" is the latest leave-by time for "arrive by", the earliest arrival for
    "leave at". Options much slower than the best one are dropped."""
    graph = _graph(planner)
    best = find_path(graph, origin, destination)
    paths = {_signature(best): best}
    rides = group_rides(best)
    bans = [(frozenset(), frozenset({r[-1][3]})) for r in rides[:-1]]
    bans += [(frozenset({line}), frozenset()) for line in dict.fromkeys(r[0][0] for r in rides)]
    for lines, changes in bans:
        try:
            alt = find_path(graph, origin, destination, lines, changes)
        except PlannerError:
            continue
        paths.setdefault(_signature(alt), alt)
    out = []
    for path in paths.values():
        if mode == "depart":
            r = plan_departing(
                planner,
                origin,
                destination,
                when,
                conditions,
                confidence,
                walk_to_minutes,
                walk_from_minutes,
                path=path,
            )
        else:
            r = plan_trip(
                planner,
                origin,
                destination,
                when,
                conditions,
                confidence,
                walk_to_minutes,
                walk_from_minutes,
                path=path,
            )
        out.append(r)
    if mode == "depart":
        out.sort(key=lambda r: (r["arrive_by"], r["transfers"]))
    else:
        out.sort(key=lambda r: (r["leave_by"], -r["transfers"]), reverse=True)
    fastest = out[0]["door_to_door_minutes"]["typical"]
    out = [r for r in out if r["door_to_door_minutes"]["typical"] <= fastest * 1.5 + 10]
    out = out[:max_options]
    fewest = min(r["transfers"] for r in out)
    for i, r in enumerate(out):
        r["label"] = (
            "Best"
            if i == 0
            else "Fewer changes"
            if r["transfers"] == fewest and r["transfers"] < out[0]["transfers"]
            else "Alternative"
        )
    return out


def _isnan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def sweet_spot(
    planner: Planner,
    origin: str,
    destination: str,
    day: date,
    conditions: TripConditions,
    start: time = time(6, 0),
    end: time = time(10, 0),
    step_minutes: int = 15,
    confidence: float = 0.9,
    walk_to_minutes: float = 0.0,
    walk_from_minutes: float = 0.0,
) -> list[dict]:
    """The trip for each arrival time in a window: when is it fastest and most predictable?"""
    out = []
    t = datetime.combine(day, start, tzinfo=LOCAL)
    stop = datetime.combine(day, end, tzinfo=LOCAL)
    while t <= stop and len(out) < 48:
        r = plan_trip(
            planner,
            origin,
            destination,
            t,
            conditions,
            confidence,
            walk_to_minutes,
            walk_from_minutes,
        )
        out.append(
            {
                "arrive_by": r["arrive_by"],
                "leave_by": r["leave_by"],
                "typical_minutes": r["door_to_door_minutes"]["typical"],
                "bad_day_minutes": r["door_to_door_minutes"]["bad_day"],
                "minutes_to_allow": round(
                    (t - datetime.fromisoformat(r["leave_by"])).total_seconds() / 60
                ),
            }
        )
        t += timedelta(minutes=step_minutes)
    return out


def _round_min(seconds: float) -> float | None:
    return None if seconds is None or math.isnan(seconds) else round(seconds / 60, 1)
