"""Live MBTA data through a caching proxy (D-032). Times are the MBTA's, in Boston time."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from transitiq_api.deps import client, state
from transitiq_api.mbta import SUBWAY_ROUTES, UpstreamError, active_now, line_status

router = APIRouter(prefix="/v1/live", tags=["live"], dependencies=[Depends(client)])


def _wrap(data, stale: bool, ttl: str) -> dict:
    return {"data": data, "stale": stale, "cache_seconds": ttl}


@router.get("/predictions", summary="Next arrivals at a stop or station (cached 20 s)")
async def predictions(
    request: Request,
    stop: str = Query(min_length=1, max_length=64, examples=["place-pktrm"]),
    route: str | None = Query(None, max_length=64, examples=["Red"]),
) -> dict:
    try:
        data, stale = await state(request).mbta.predictions(stop, route)
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    return _wrap(data, stale, "20")


@router.get("/vehicles", summary="Vehicles on one or more routes right now (cached 10 s)")
async def vehicles(
    request: Request,
    route: str = Query(
        min_length=1,
        max_length=400,
        pattern=r"^[A-Za-z0-9._\-]+(,[A-Za-z0-9._\-]+){0,11}$",
        examples=["Red", "Green-B,Green-C,Green-D,Green-E"],
        description="a route id, or up to 12 separated by commas",
    ),
) -> dict:
    route = ",".join(sorted(set(route.split(","))))  # one cache entry per set of routes
    try:
        data, stale = await state(request).mbta.vehicles(route)
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    return _wrap(data, stale, "10")


@router.get("/alerts", summary="Current MBTA alerts for one or more routes (cached 60 s)")
async def alerts(
    request: Request,
    route: list[str] = Query(min_length=1, max_length=10, examples=[["Red"]]),
) -> dict:
    try:
        data, stale = await state(request).mbta.alerts(tuple(sorted(route)))
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    return _wrap(data, stale, "60")


@router.get("/status", summary="How each subway line is running right now, from MBTA alerts")
async def status(request: Request) -> dict:
    try:
        alerts, stale = await state(request).mbta.alerts(SUBWAY_ROUTES)
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    return _wrap(line_status(alerts, datetime.now(UTC)), stale, "60")


@router.get(
    "/accessibility",
    summary="Elevator, escalator and access problems right now, optionally at given stations",
)
async def accessibility(
    request: Request,
    station: list[str] | None = Query(None, max_length=20, examples=[["place-pktrm"]]),
) -> dict:
    try:
        alerts, stale = await state(request).mbta.access_alerts()
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    alerts = active_now(alerts, datetime.now(UTC))
    if station:
        alerts = [a for a in alerts if set(a["stops"]) & set(station)]
    data = [{k: a[k] for k in ("alert_id", "effect", "header", "stops")} for a in alerts]
    return _wrap(data, stale, "120")
