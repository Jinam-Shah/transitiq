"""Trips between any two MBTA stations or stops: subway, bus, Silver Line, rail (D-037, D-038)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from transitiq_api.deps import client, state
from transitiq_api.planner import LOCAL
from transitiq_api.routers.planner import _trip_conditions
from transitiq_api.transit.journeys import (
    Ends,
    best_by_arrival,
    describe,
    options,
    options_arriving_by,
)

router = APIRouter(prefix="/v1", tags=["journeys"], dependencies=[Depends(client)])
PLACE_ID = r"^[A-Za-z0-9_.:\-]{1,64}$"


def _transit(request: Request):
    t = state(request).transit
    t.ensure()
    if not t.ready:
        detail = "the MBTA timetable is loading; try again in a minute"
        if t.error:
            detail = f"the MBTA timetable could not be loaded ({t.error})"
        raise HTTPException(503, detail)
    return t


def _place(t, place_id: str):
    p = t.places.get(place_id)
    if p is None:
        raise HTTPException(404, f"no MBTA station or stop {place_id}")
    return p


@router.get(
    "/places/suggest",
    summary="Stations and stops matching what is typed (subway, bus, Silver Line, rail, ferry)",
)
async def suggest(request: Request, q: str = Query(min_length=1, max_length=80)) -> dict:
    t = state(request).transit
    t.ensure()
    return {"data": t.places.suggest(q) if t.ready else [], "ready": t.ready}


@router.get(
    "/places/nearby",
    summary="The closest stations and stops to a point, with walking minutes",
    description="For suggesting where to start. The point is used for this answer only.",
)
async def nearby(
    request: Request,
    lat: float = Query(ge=41.0, le=43.5),
    lon: float = Query(ge=-72.5, le=-69.5),
    radius: int = Query(800, ge=100, le=2000, description="metres"),
    limit: int = Query(5, ge=1, le=10),
) -> dict:
    t = _transit(request)
    return {"data": t.places.nearby(lat, lon, radius, limit)}


@router.get("/places/lookup", summary="One station or stop by id")
async def lookup(request: Request, id: str = Query(pattern=PLACE_ID)) -> dict:
    t = _transit(request)
    p = _place(t, id)
    return {**p.public(), "show_town": False}


def _when(depart_at: datetime | None, arrive_by: datetime | None) -> tuple[datetime, str]:
    if depart_at is not None and arrive_by is not None:
        raise HTTPException(400, "give depart_at or arrive_by, not both")
    when = arrive_by or depart_at or datetime.now(LOCAL)
    if when.tzinfo is None:
        when = when.replace(tzinfo=LOCAL)
    return when.astimezone(LOCAL), ("arrive" if arrive_by is not None else "depart")


@router.get(
    "/journeys",
    summary="Trip options between two MBTA stations or stops, mixing bus, subway and rail",
    description=(
        "`from` and `to` are place ids from /v1/places/suggest or /nearby (a station such as "
        "`place-lngmd`, or a stop). Timed by the MBTA schedule; walking to the first stop and "
        "from the last one is added as given. Subway legs also get the Leave-By model's spread, "
        "so `reliability.safe_depart` says when to leave to be on time on most days (D-038)."
    ),
)
async def journeys(
    request: Request,
    from_: str = Query(alias="from", pattern=PLACE_ID, examples=["place-lngmd"]),
    to: str = Query(pattern=PLACE_ID, examples=["place-alfcl"]),
    depart_at: datetime | None = Query(None, examples=["2026-12-23T08:00"]),
    arrive_by: datetime | None = Query(None, examples=["2026-12-23T09:00"]),
    walk_to_minutes: int = Query(0, ge=0, le=60),
    walk_from_minutes: int = Query(0, ge=0, le=60),
    confidence: float = Query(0.9),
) -> dict:
    s = state(request)
    t = _transit(request)
    a, b = _place(t, from_), _place(t, to)
    if a.id == b.id:
        raise HTTPException(400, "from and to are the same place")
    when, mode = _when(depart_at, arrive_by)
    day = when.date()
    seconds = when.hour * 3600 + when.minute * 60

    def plan():
        d = t.tt.day(day)
        ends = Ends.between(t.net, a, b)
        if mode == "arrive":
            return d, options_arriving_by(t.net, d, ends, seconds - walk_from_minutes * 60)
        return d, options(t.net, d, ends, seconds + walk_to_minutes * 60)

    d, found = await run_in_threadpool(plan)
    conditions = None
    if s.planner is not None:
        conditions = await _trip_conditions(request, [day - timedelta(days=1), day])
    described = await run_in_threadpool(
        lambda: [
            describe(
                t.tt,
                d,
                j,
                a,
                b,
                walk_to_minutes,
                walk_from_minutes,
                s.planner,
                conditions,
                confidence,
            )
            for j in found
        ]
    )
    return {
        "from": a.public(),
        "to": b.public(),
        "mode": mode,
        "when": when.isoformat(timespec="minutes"),
        "options": described,
        "timetable": (t.tt.feed.get("feed_version") or [None])[0],
    }


@router.get(
    "/journeys/best-time",
    summary="How much time to allow for each arrival time in a window (when is it best to go?)",
)
async def best_time(
    request: Request,
    from_: str = Query(alias="from", pattern=PLACE_ID),
    to: str = Query(pattern=PLACE_ID),
    day: date = Query(examples=["2026-12-23"]),
    start: time = Query(time(7, 0)),
    end: time = Query(time(10, 0)),
    step_minutes: int = Query(15, ge=10, le=60),
    walk_to_minutes: int = Query(0, ge=0, le=60),
    walk_from_minutes: int = Query(0, ge=0, le=60),
    confidence: float = Query(0.9),
) -> dict:
    s = state(request)
    t = _transit(request)
    a, b = _place(t, from_), _place(t, to)
    first, last = start.hour * 60 + start.minute, end.hour * 60 + end.minute
    if last <= first:
        raise HTTPException(400, "end must be after start")
    if (last - first) / step_minutes > 24:
        raise HTTPException(400, "at most 24 points: widen step_minutes or narrow the window")
    targets = [m * 60 for m in range(first, last + 1, step_minutes)]
    key = ("best-time", a.id, b.id, day, first, last, step_minutes, walk_to_minutes,
           walk_from_minutes, confidence)  # fmt: skip
    conditions = None
    if s.planner is not None:
        conditions = await _trip_conditions(request, [day - timedelta(days=1), day])

    async def compute():
        def run():
            d = t.tt.day(day)
            ends = Ends.between(t.net, a, b)
            found = best_by_arrival(t.net, d, ends, [x - walk_from_minutes * 60 for x in targets])
            points = []
            for target, j in zip(targets, found, strict=True):
                if j is None:
                    continue
                r = describe(t.tt, d, j, a, b, walk_to_minutes, walk_from_minutes, s.planner,
                             conditions, confidence)  # fmt: skip
                arrive_by = datetime.combine(day, time(0), tzinfo=LOCAL) + timedelta(seconds=target)
                leave = datetime.fromisoformat(r["reliability"]["safe_depart"])
                points.append(
                    {
                        "arrive_by": arrive_by.isoformat(timespec="minutes"),
                        "leave_by": r["reliability"]["safe_depart"],
                        "typical_minutes": r["minutes"],
                        "bad_day_minutes": r["minutes"] + r["reliability"]["extra_minutes"],
                        "minutes_to_allow": round((arrive_by - leave).total_seconds() / 60),
                    }
                )
            return points

        return await run_in_threadpool(run)

    points, _ = await s.cache.get_or_set(key, 600.0, compute)
    if not points:
        raise HTTPException(404, "no trips in that window")
    best = min(points, key=lambda x: (x["minutes_to_allow"], x["arrive_by"]))
    return {"from": a.public(), "to": b.public(), "day": day.isoformat(), "confidence": confidence,
            "points": points, "best": best}  # fmt: skip
