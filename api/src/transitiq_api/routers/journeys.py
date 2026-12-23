"""Door-to-door trips on the whole network: walk, bus, subway, Commuter Rail (D-037)."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from transitiq_api.deps import client, state
from transitiq_api.planner import LOCAL
from transitiq_api.routers.planner import _trip_conditions
from transitiq_api.transit.journeys import describe, options, options_arriving_by
from transitiq_api.transit.places import PlaceError

router = APIRouter(prefix="/v1", tags=["journeys"], dependencies=[Depends(client)])


def _transit(request: Request):
    t = state(request).transit
    t.ensure()
    if not t.ready:
        detail = "the MBTA timetable is loading; try again in a minute"
        if t.error:
            detail = f"the MBTA timetable could not be loaded ({t.error})"
        raise HTTPException(503, detail)
    return t


@router.get(
    "/places/suggest",
    summary="Stations and stops matching what is typed (subway, bus, Silver Line, rail, ferry)",
)
async def suggest(request: Request, q: str = Query(min_length=1, max_length=80)) -> dict:
    t = state(request).transit
    t.ensure()
    return {"data": t.suggest(q) if t.ready else [], "ready": t.ready}


@router.get("/places/resolve", summary="Address, Google Maps link, coordinates or station -> point")
async def resolve(request: Request, q: str = Query(min_length=1, max_length=500)) -> dict:
    s = state(request)
    try:
        return await s.places.resolve(q, stops=s.transit.find_stop if s.transit.ready else None)
    except PlaceError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get(
    "/journeys",
    summary="Trip options between any two places, mixing walking, bus, subway and rail",
    description=(
        "`from` and `to` take a street address or place name (OpenStreetMap), a Google Maps "
        "link, `lat,lon`, or an MBTA station. Timed by the MBTA schedule; subway legs also get "
        "the Leave-By model's spread, so `reliability.safe_depart` says when to leave to be on "
        "time on most days (D-037)."
    ),
)
async def journeys(
    request: Request,
    from_: str = Query(alias="from", min_length=1, max_length=500, examples=["42.3375,-71.1050"]),
    to: str = Query(min_length=1, max_length=500, examples=["Alewife"]),
    depart_at: datetime | None = Query(None, examples=["2026-12-23T08:00"]),
    arrive_by: datetime | None = Query(None, examples=["2026-12-23T09:00"]),
    confidence: float = Query(0.9),
) -> dict:
    s = state(request)
    t = _transit(request)
    if depart_at is not None and arrive_by is not None:
        raise HTTPException(400, "give depart_at or arrive_by, not both")
    when = arrive_by or depart_at or datetime.now(LOCAL)
    if when.tzinfo is None:
        when = when.replace(tzinfo=LOCAL)
    when = when.astimezone(LOCAL)
    try:
        a = await s.places.resolve(from_, stops=t.find_stop)
        b = await s.places.resolve(to, stops=t.find_stop)
    except PlaceError as exc:
        raise HTTPException(404, str(exc)) from exc
    day = when.date()
    seconds = when.hour * 3600 + when.minute * 60
    o, d = (a["lat"], a["lon"]), (b["lat"], b["lon"])

    def plan():
        tt, net = t.tt, t.net
        timetable_day = tt.day(day)
        if arrive_by is not None:
            return timetable_day, options_arriving_by(net, timetable_day, o, d, seconds)
        return timetable_day, options(net, timetable_day, o, d, seconds)

    timetable_day, found = await run_in_threadpool(plan)
    conditions = None
    if s.planner is not None:
        conditions = await _trip_conditions(request, [day - timedelta(days=1), day])
    place = lambda p: {"label": p["label"], "lat": p["lat"], "lon": p["lon"]}  # noqa: E731
    described = await run_in_threadpool(
        lambda: [
            describe(t.tt, timetable_day, j, place(a), place(b), s.planner, conditions, confidence)
            for j in found
        ]
    )
    return {
        "from": {**place(a), "source": a["source"], "alternatives": a.get("alternatives", [])[:3]},
        "to": {**place(b), "source": b["source"], "alternatives": b.get("alternatives", [])[:3]},
        "mode": "arrive" if arrive_by is not None else "depart",
        "when": when.isoformat(timespec="minutes"),
        "options": described,
        "timetable": (t.tt.feed.get("feed_version") or [None])[0],
    }
