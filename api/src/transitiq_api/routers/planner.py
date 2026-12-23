"""Leave-By Planner endpoints (spec D2)."""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from transitiq_api.deps import client, planner, state
from transitiq_api.mbta import LINE_ROUTES, SUBWAY_ROUTES, UpstreamError, alert_features
from transitiq_api.planner import LOCAL, Conditions, PlannerError, calendar_fallback
from transitiq_api.trips import plan_options, plan_trip, sweet_spot
from transitiq_api.weather import weather_at

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/planner", tags=["planner"], dependencies=[Depends(client)])


@router.get("/stations", summary="Subway stations the planner can answer for, with names")
async def stations(request: Request, line: str | None = None, p=Depends(planner)) -> list[dict]:
    rows = p.stations(line)
    db = state(request).db
    if db is not None and rows:
        names = await db.fetch_all(
            "SELECT stop_id, stop_name FROM gold.dim_stop WHERE stop_id = ANY(%s)",
            ([r["station_id"] for r in rows],),
        )
        lookup = {n["stop_id"]: n["stop_name"] for n in names}
        rows = [{**r, "name": lookup.get(r["station_id"])} for r in rows]
    return rows


async def _calendar(request: Request, days: list[date]) -> dict[date, tuple[int, str, int]]:
    return await calendar_for(state(request), days)


async def calendar_for(s, days: list[date]) -> dict[date, tuple[int, str, int]]:
    """Day of week, day type and holiday flag from gold.dim_date (a fallback rule without it)."""
    out = {d: calendar_fallback(d) for d in days}
    db = s.db
    if db is not None:
        rows = await db.fetch_all(
            "SELECT date, day_of_week, day_type, is_holiday::int AS is_holiday "
            "FROM gold.dim_date WHERE date = ANY(%s)",
            (days,),
        )
        out.update({r["date"]: (r["day_of_week"], r["day_type"], r["is_holiday"]) for r in rows})
    return out


@router.get(
    "/leave-by",
    summary="When to leave to arrive on time on N% of days like this one",
    description=(
        "Direct trips between two stations on one subway line. The journey (waiting plus "
        "riding) comes from quantile models trained on a year of MBTA LAMP history (D-027) and "
        "calibrated on held-out days; walking times are added as given. `schedule` shows what "
        "the official timetable alone would suggest, for comparison."
    ),
)
async def leave_by(
    request: Request,
    origin: str = Query(examples=["place-davis"], description="station id (place-...)"),
    destination: str = Query(examples=["place-pktrm"]),
    arrive_by: datetime = Query(
        description="ISO time; without an offset it is read as Boston time",
        examples=["2026-12-23T09:00"],
    ),
    confidence: float = Query(0.9, description="0.5, 0.8, 0.9 or 0.95"),
    walk_to_minutes: float = Query(0, ge=0, le=60, description="home to the origin platform"),
    walk_from_minutes: float = Query(0, ge=0, le=60, description="destination platform to door"),
    p=Depends(planner),
) -> dict:
    s = state(request)
    if arrive_by.tzinfo is None:
        arrive_by = arrive_by.replace(tzinfo=LOCAL)
    try:
        line, _ = p.resolve(origin, destination)
    except PlannerError as exc:
        raise HTTPException(404, str(exc)) from exc
    local_day = arrive_by.astimezone(LOCAL).date()
    days = [local_day - timedelta(days=1), local_day]
    calendar = await _calendar(request, days)
    forecast = None
    try:
        forecast, _ = await s.weather.forecast()
    except Exception as exc:  # the answer is still useful without weather
        log.warning("weather forecast unavailable: %s", exc)
    alerts = None
    try:  # works without a key too, at the MBTA's lower anonymous limit (cached 60 s)
        alerts, _ = await s.mbta.alerts(LINE_ROUTES.get(line, (line,)))
    except UpstreamError as exc:
        log.warning("MBTA alerts unavailable: %s", exc)

    def conditions(at: datetime) -> Conditions:
        d = at.astimezone(LOCAL).date()
        dow, day_type, holiday = calendar.get(d) or calendar_fallback(d)
        return Conditions(
            day_of_week=dow,
            day_type=day_type,
            is_holiday=holiday,
            weather=weather_at(forecast, at),
            alerts=alert_features(alerts, at) if alerts is not None else None,
        )

    try:
        return await run_in_threadpool(
            p.leave_by,
            origin,
            destination,
            arrive_by,
            conditions,
            confidence,
            walk_to_minutes,
            walk_from_minutes,
        )
    except PlannerError as exc:
        raise HTTPException(400, str(exc)) from exc


async def _trip_conditions(request: Request, days: list[date]):
    return await trip_conditions(state(request), days)


async def trip_conditions(s, days: list[date]):
    """Conditions for any (time, line): calendar, forecast, and that line's alerts."""
    calendar = await calendar_for(s, days)
    forecast = None
    try:
        forecast, _ = await s.weather.forecast()
    except Exception as exc:
        log.warning("weather forecast unavailable: %s", exc)
    alerts = None
    try:  # one call for every subway route, split by line below
        alerts, _ = await s.mbta.alerts(SUBWAY_ROUTES)
    except UpstreamError as exc:
        log.warning("MBTA alerts unavailable: %s", exc)
    by_line = {}
    if alerts is not None:
        for line, routes in LINE_ROUTES.items():
            by_line[line] = [a for a in alerts if set(a.get("routes") or []) & set(routes)]

    def conditions(at: datetime, line: str) -> Conditions:
        d = at.astimezone(LOCAL).date()
        dow, day_type, holiday = calendar.get(d) or calendar_fallback(d)
        mine = by_line.get(line) if alerts is not None else None
        return Conditions(
            day_of_week=dow,
            day_type=day_type,
            is_holiday=holiday,
            weather=weather_at(forecast, at),
            alerts=alert_features(mine, at) if mine is not None else None,
        )

    return conditions


@router.get(
    "/trip",
    summary="Leave-by for any two subway stations, with transfers (Green, Park Street, Red...)",
    description=(
        "Finds the quickest subway path between two stations (D-035), up to four legs, and "
        "plans it backwards from the arrival time: each leg's departure is the model's "
        "N% journey time before the next leg, with 3 minutes for each transfer. Each leg "
        "lists the Green Line branches riders actually took between its stations."
    ),
)
async def trip(
    request: Request,
    origin: str = Query(examples=["place-lngmd"], description="station id (place-...)"),
    destination: str = Query(examples=["place-alfcl"]),
    arrive_by: datetime = Query(
        description="ISO time; without an offset it is read as Boston time",
        examples=["2026-12-23T09:00"],
    ),
    confidence: float = Query(0.9, description="0.5, 0.8, 0.9 or 0.95"),
    walk_to_minutes: float = Query(0, ge=0, le=60),
    walk_from_minutes: float = Query(0, ge=0, le=60),
    p=Depends(planner),
) -> dict:
    if arrive_by.tzinfo is None:
        arrive_by = arrive_by.replace(tzinfo=LOCAL)
    day = arrive_by.astimezone(LOCAL).date()
    conditions = await _trip_conditions(request, [day - timedelta(days=1), day])
    try:
        return await run_in_threadpool(
            plan_trip,
            p,
            origin,
            destination,
            arrive_by,
            conditions,
            confidence,
            walk_to_minutes,
            walk_from_minutes,
        )
    except PlannerError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get(
    "/trips",
    summary="Up to 3 ways to make a trip, best first: arrive by a time, or leave at a time",
    description=(
        "Like /trip, plus alternatives (the best path without its change station, or without "
        "one of its lines), each planned the same way (D-036). Give `arrive_by` for the "
        'latest time to leave, or `depart_at` ("leave now") for the earliest arrival.'
    ),
)
async def trips(
    request: Request,
    origin: str = Query(examples=["place-lngmd"]),
    destination: str = Query(examples=["place-alfcl"]),
    arrive_by: datetime | None = Query(None, examples=["2026-12-23T09:00"]),
    depart_at: datetime | None = Query(None, examples=["2026-12-23T08:00"]),
    confidence: float = Query(0.9, description="0.5, 0.8, 0.9 or 0.95"),
    walk_to_minutes: float = Query(0, ge=0, le=60),
    walk_from_minutes: float = Query(0, ge=0, le=60),
    options: int = Query(3, ge=1, le=3),
    p=Depends(planner),
) -> dict:
    if (arrive_by is None) == (depart_at is None):
        raise HTTPException(400, "give exactly one of arrive_by or depart_at")
    mode = "arrive" if arrive_by is not None else "depart"
    when = arrive_by or depart_at
    if when.tzinfo is None:
        when = when.replace(tzinfo=LOCAL)
    day = when.astimezone(LOCAL).date()
    conditions = await _trip_conditions(
        request, [day - timedelta(days=1), day, day + timedelta(days=1)]
    )
    try:
        found = await run_in_threadpool(
            plan_options,
            p,
            origin,
            destination,
            when,
            conditions,
            mode,
            confidence,
            walk_to_minutes,
            walk_from_minutes,
            options,
        )
    except PlannerError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"mode": mode, "options": found}


@router.get(
    "/sweet-spot",
    summary="How much time to allow for each arrival time in a window (when is it best to go?)",
)
async def sweet(
    request: Request,
    origin: str = Query(examples=["place-lngmd"]),
    destination: str = Query(examples=["place-alfcl"]),
    day: date = Query(examples=["2026-12-23"]),
    start: time = Query(time(6, 0)),
    end: time = Query(time(10, 0)),
    step_minutes: int = Query(15, ge=10, le=60),
    confidence: float = Query(0.9),
    walk_to_minutes: float = Query(0, ge=0, le=60),
    walk_from_minutes: float = Query(0, ge=0, le=60),
    p=Depends(planner),
) -> dict:
    if end <= start:
        raise HTTPException(400, "end must be after start")
    span = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    if span / step_minutes > 24:
        raise HTTPException(400, "at most 24 points: widen step_minutes or narrow the window")
    conditions = await _trip_conditions(request, [day - timedelta(days=1), day])
    key = (
        "sweet",
        p.run,
        origin,
        destination,
        day,
        start,
        end,
        step_minutes,
        confidence,
        walk_to_minutes,
        walk_from_minutes,
    )

    async def compute():
        return await run_in_threadpool(
            sweet_spot,
            p,
            origin,
            destination,
            day,
            conditions,
            start,
            end,
            step_minutes,
            confidence,
            walk_to_minutes,
            walk_from_minutes,
        )

    try:
        points, _ = await state(request).cache.get_or_set(key, 600.0, compute)
    except PlannerError as exc:
        raise HTTPException(400, str(exc)) from exc
    best = min(points, key=lambda x: (x["minutes_to_allow"], x["arrive_by"]))
    return {
        "origin": origin,
        "destination": destination,
        "day": day.isoformat(),
        "confidence": confidence,
        "points": points,
        "best": best,
    }
