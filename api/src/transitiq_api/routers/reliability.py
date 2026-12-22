"""Reliability endpoints, read from the published gold tables (aggregates only; spec J).

All SQL is parameterised. Windows ("last N days") are relative to the newest data in each
table, not to today, so the answers stay meaningful when the laptop pipeline pauses.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from transitiq_api.deps import client, db

router = APIRouter(prefix="/v1", tags=["reliability"], dependencies=[Depends(client)])

Mode = Literal["subway", "light_rail", "bus", "commuter_rail", "ferry"]
DayType = Literal["weekday", "saturday", "sunday", "holiday"]
GHOST_MODES = {"commuter_rail": 2, "bus": 3, "ferry": 4}


@router.get("/routes", summary="Routes, optionally by mode")
async def routes(mode: Mode | None = None, database=Depends(db)) -> list[dict]:
    return await database.fetch_all(
        "SELECT route_id, route_name, route_short_name, mode, color FROM gold.dim_route "
        "WHERE (%(mode)s::text IS NULL OR mode = %(mode)s) "
        "ORDER BY route_sort_order NULLS LAST, route_id",
        {"mode": mode},
    )


@router.get(
    "/routes/{route_id}",
    summary="A route's reliability: overall and by 15-minute bucket of the day",
    description=(
        "on_time_rate: share of subway segments no slower than schedule + 60 s. "
        "headway_adherence: share of headways within 150% of scheduled. ghost_rate: share of "
        "judged bus / commuter-rail / ferry trips that never ran (real-time collector)."
    ),
)
async def route_detail(route_id: str, day_type: DayType = "weekday", database=Depends(db)):
    route = await database.fetch_one(
        "SELECT route_id, route_name, route_short_name, mode, color FROM gold.dim_route "
        "WHERE route_id = %s",
        (route_id,),
    )
    if route is None:
        raise HTTPException(404, f"unknown route {route_id}")
    overall = await database.fetch_one(
        """
        SELECT
            sum(on_time_rate * segments) / nullif(sum(segments) FILTER (
                WHERE on_time_rate IS NOT NULL), 0) AS on_time_rate,
            sum(headway_adherence * arrivals) / nullif(sum(arrivals) FILTER (
                WHERE headway_adherence IS NOT NULL), 0) AS headway_adherence,
            sum(bunching_events) AS bunching_events,
            sum(judged_trips) AS judged_trips,
            sum(ghost_trips) AS ghost_trips,
            sum(ghost_trips)::double precision / nullif(sum(judged_trips), 0) AS ghost_rate
        FROM gold.mart_reliability_route_hour
        WHERE route_id = %s AND day_type = %s
        """,
        (route_id, day_type),
    )
    by_bucket = await database.fetch_all(
        """
        SELECT r.time_bucket, b.bucket_start, r.on_time_rate, r.travel_ratio_p50,
               r.travel_ratio_p90, r.headway_adherence, r.bunching_index, r.ghost_rate,
               r.segments, r.arrivals, r.judged_trips
        FROM gold.mart_reliability_route_hour AS r
        JOIN gold.dim_time_bucket AS b ON b.bucket = r.time_bucket
        WHERE r.route_id = %s AND r.day_type = %s
        ORDER BY r.time_bucket
        """,
        (route_id, day_type),
    )
    return {**route, "day_type": day_type, "overall": overall, "by_time_bucket": by_bucket}


@router.get("/stations", summary="Find stations by name")
async def stations(
    q: str = Query(min_length=2, max_length=60, description="part of the station name"),
    limit: int = Query(20, ge=1, le=100),
    database=Depends(db),
) -> list[dict]:
    return await database.fetch_all(
        "SELECT stop_id AS station_id, stop_name, municipality, lat, lon, wheelchair_boarding, "
        "in_current_gtfs FROM gold.dim_stop "
        "WHERE location_type = 1 AND stop_name ILIKE %s ORDER BY stop_name LIMIT %s",
        (f"%{q}%", limit),
    )


@router.get(
    "/stations/{station_id}",
    summary="A station: expected wait by time of day, and elevator/escalator outages",
)
async def station_detail(station_id: str, day_type: DayType = "weekday", database=Depends(db)):
    station = await database.fetch_one(
        "SELECT stop_id AS station_id, stop_name, municipality, lat, lon, wheelchair_boarding, "
        "in_current_gtfs FROM gold.dim_stop WHERE stop_id = %s",
        (station_id,),
    )
    if station is None:
        raise HTTPException(404, f"unknown station {station_id}")
    waits = await database.fetch_all(
        """
        SELECT s.time_bucket, b.bucket_start,
               sum(s.expected_wait_seconds * s.arrivals) / nullif(sum(s.arrivals), 0)
                   AS expected_wait_seconds,
               max(s.wait_p90_seconds) AS wait_p90_seconds,
               sum(s.arrivals) AS arrivals
        FROM gold.mart_stop_reliability AS s
        JOIN gold.dim_time_bucket AS b ON b.bucket = s.time_bucket
        WHERE s.station_id = %s AND s.day_type = %s
        GROUP BY s.time_bucket, b.bucket_start
        ORDER BY s.time_bucket
        """,
        (station_id, day_type),
    )
    outages = await database.fetch_all(
        "SELECT facility_id, facility_type, facility_name, start_ts, end_ts, duration_hours "
        "FROM gold.fact_facility_outage WHERE station_id = %s AND end_ts IS NULL "
        "ORDER BY start_ts DESC",
        (station_id,),
    )
    return {**station, "day_type": day_type, "wait_by_time_bucket": waits, "outages_now": outages}


@router.get(
    "/ghost-trips/leaderboard",
    summary="Routes with the highest share of scheduled trips that never ran",
    description=(
        "From the real-time collector (D-021, D-022, D-028): a trip is judged only when the "
        "collector covered all of it and its route reported positions that day. Canceled "
        "trips were announced to riders, so they are counted separately, not as judged."
    ),
)
async def ghost_leaderboard(
    mode: Literal["bus", "commuter_rail", "ferry"] | None = None,
    min_judged: int = Query(10, ge=1),
    limit: int = Query(20, ge=1, le=100),
    database=Depends(db),
) -> list[dict]:
    return await database.fetch_all(
        """
        SELECT g.route_id, r.route_name, r.mode,
               count(*) FILTER (WHERE g.status <> 'canceled') AS judged_trips,
               count(*) FILTER (WHERE g.status = 'ghost') AS ghost_trips,
               count(*) FILTER (WHERE g.status = 'canceled') AS canceled_trips,
               count(*) FILTER (WHERE g.status = 'ghost')::double precision
                   / nullif(count(*) FILTER (WHERE g.status <> 'canceled'), 0) AS ghost_rate,
               min(g.service_date) AS first_day, max(g.service_date) AS last_day
        FROM gold.fact_ghost_trip AS g
        LEFT JOIN gold.dim_route AS r USING (route_id)
        WHERE (%(rt)s::int IS NULL OR g.route_type = %(rt)s)
        GROUP BY g.route_id, r.route_name, r.mode
        HAVING count(*) FILTER (WHERE g.status <> 'canceled') >= %(min)s
        ORDER BY ghost_rate DESC NULLS LAST, ghost_trips DESC, g.route_id
        LIMIT %(limit)s
        """,
        {"rt": GHOST_MODES.get(mode) if mode else None, "min": min_judged, "limit": limit},
    )


@router.get("/ghost-trips/summary", summary="Ghost-trip rate by mode")
async def ghost_summary(database=Depends(db)) -> list[dict]:
    return await database.fetch_all(
        """
        SELECT CASE route_type WHEN 2 THEN 'commuter_rail' WHEN 3 THEN 'bus'
                               WHEN 4 THEN 'ferry' END AS mode,
               count(*) FILTER (WHERE status <> 'canceled') AS judged_trips,
               count(*) FILTER (WHERE status = 'ghost') AS ghost_trips,
               count(*) FILTER (WHERE status = 'canceled') AS canceled_trips,
               count(*) FILTER (WHERE status = 'ghost')::double precision
                   / nullif(count(*) FILTER (WHERE status <> 'canceled'), 0) AS ghost_rate,
               min(service_date) AS first_day, max(service_date) AS last_day
        FROM gold.fact_ghost_trip GROUP BY 1 ORDER BY 1
        """
    )


@router.get(
    "/bunching/leaderboard",
    summary="Routes with the most bunching events in the last N days of data",
    description="Bunching: a vehicle within 25% of the scheduled headway of the one before.",
)
async def bunching_leaderboard(
    mode: Literal["subway", "bus"] = "bus",
    days: int = Query(30, ge=1, le=90),
    limit: int = Query(20, ge=1, le=100),
    database=Depends(db),
) -> list[dict]:
    return await database.fetch_all(
        """
        WITH recent AS (
            SELECT * FROM gold.fact_bunching_event
            WHERE mode = %(mode)s
              AND ts >= (SELECT max(ts) FROM gold.fact_bunching_event WHERE mode = %(mode)s)
                        - make_interval(days => %(days)s)
        )
        SELECT e.route_id, r.route_name, count(*) AS bunching_events,
               count(*) FILTER (WHERE e.after_long_gap) AS after_long_gap,
               min(e.ts) AS first_ts, max(e.ts) AS last_ts
        FROM recent AS e LEFT JOIN gold.dim_route AS r USING (route_id)
        GROUP BY e.route_id, r.route_name
        ORDER BY bunching_events DESC, e.route_id
        LIMIT %(limit)s
        """,
        {"mode": mode, "days": days, "limit": limit},
    )


@router.get("/accessibility/outages", summary="Elevator and escalator outages")
async def outages(
    status: Literal["active", "recent"] = "active",
    facility_type: Literal["elevator", "escalator"] | None = None,
    days: int = Query(30, ge=1, le=180, description="for status=recent"),
    limit: int = Query(100, ge=1, le=500),
    database=Depends(db),
) -> list[dict]:
    return await database.fetch_all(
        """
        SELECT o.facility_id, o.facility_type, o.facility_name, o.station_id,
               s.stop_name AS station_name, o.start_ts, o.end_ts, o.duration_hours
        FROM gold.fact_facility_outage AS o
        LEFT JOIN gold.dim_stop AS s ON s.stop_id = o.station_id
        WHERE (%(type)s::text IS NULL OR o.facility_type = %(type)s)
          AND CASE WHEN %(status)s = 'active' THEN o.end_ts IS NULL
                   ELSE o.start_ts >= (SELECT max(start_ts) FROM gold.fact_facility_outage)
                                      - make_interval(days => %(days)s) END
        ORDER BY o.start_ts DESC
        LIMIT %(limit)s
        """,
        {"type": facility_type, "status": status, "days": days, "limit": limit},
    )
