"""The MBTA network for maps and pickers: every route, its track shapes and stations (D-035).

Straight from the MBTA V3 API, reduced and cached for a day: subway, the four Green Line
branches, the Silver Line, buses, Commuter Rail and ferries. Reliability history and the
Leave-By model cover the subway only (LAMP publishes subway history; see D-035).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from transitiq_api.deps import client, state
from transitiq_api.mbta import UpstreamError

router = APIRouter(prefix="/v1/network", tags=["network"], dependencies=[Depends(client)])
KINDS = ("subway", "light_rail", "silver_line", "bus", "commuter_rail", "ferry")
KIND_HELP = f"any of {', '.join(KINDS)}"


@router.get("/routes", summary="Every MBTA route with its name, colour and kind (cached a day)")
async def routes(
    request: Request,
    kind: list[str] | None = Query(None, description=KIND_HELP),
) -> dict:
    try:
        data, stale = await state(request).mbta.routes()
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    if kind:
        data = [r for r in data if r["kind"] in kind]
    return {"data": data, "stale": stale}


@router.get(
    "/routes/{route_id}",
    summary="Track shapes and ordered stations of a route's main patterns (cached a day)",
)
async def route_network(
    request: Request,
    route_id: str = Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$"),
) -> dict:
    try:
        data, stale = await state(request).mbta.network(route_id)
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    if not data["patterns"]:
        raise HTTPException(404, f"no route {route_id}")
    return {"data": data, "stale": stale}


@router.get(
    "/stations/{station_id}/routes",
    summary="Every route serving a station: subway, Silver Line, Commuter Rail, buses (a day)",
)
async def station_routes(
    request: Request,
    station_id: str = Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$"),
) -> dict:
    try:
        data, stale = await state(request).mbta.station_routes(station_id)
    except UpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"data": data, "stale": stale}
