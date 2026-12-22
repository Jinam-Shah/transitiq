"""Live MBTA data through a caching proxy (D-032). Times are the MBTA's, in Boston time."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from transitiq_api.deps import client, state
from transitiq_api.mbta import UpstreamError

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


@router.get("/vehicles", summary="Vehicles on a route right now (cached 10 s)")
async def vehicles(
    request: Request, route: str = Query(min_length=1, max_length=64, examples=["Red"])
) -> dict:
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
