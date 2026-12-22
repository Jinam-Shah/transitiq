"""Leave-By Planner endpoints (spec D2)."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from transitiq_api.deps import client, planner, state
from transitiq_api.mbta import LINE_ROUTES, UpstreamError, alert_features
from transitiq_api.planner import LOCAL, Conditions, PlannerError, calendar_fallback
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
    out = {d: calendar_fallback(d) for d in days}
    db = state(request).db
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
