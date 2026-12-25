"""The public gold tables Ask TransitIQ may query, and the prompt that describes them (D-040).

Only aggregate, public MBTA-derived tables are listed. Nothing from the web app's `app` schema
(saved trips, push subscriptions, settings) or the API's `api` schema is ever described to the
model or readable by the read-only role.
"""

from __future__ import annotations

# table -> (what one row is, {column: meaning}); a column without a meaning is self-explanatory
TABLES: dict[str, tuple[str, dict[str, str]]] = {
    "dim_route": (
        "one row per MBTA route",
        {
            "route_id": "e.g. 'Red', 'Orange', 'Blue', 'Green-B', 'Green-C', 'Green-D', "
            "'Green-E', 'Mattapan', bus '1', '39', 'SL1', commuter rail 'CR-Worcester'",
            "route_name": "long name, e.g. 'Red Line', 'Green Line B'",
            "route_short_name": "bus number shown on the bus, e.g. '39'",
            "route_type": "0 light rail, 1 subway, 2 commuter rail, 3 bus, 4 ferry",
            "mode": "'subway' (Red/Orange/Blue), 'light_rail' (Green branches, Mattapan), "
            "'bus', 'commuter_rail', 'ferry'",
            "color": "hex colour such as '#ED8B00'",
            "line_id": "",
            "route_sort_order": "",
        },
    ),
    "dim_stop": (
        "one row per stop, platform or station",
        {
            "stop_id": "platform/stop id, e.g. '70075'; stations are 'place-...' ids",
            "stop_name": "e.g. 'Park Street', 'Harvard'",
            "parent_station": "station id of a platform, null for a station or plain bus stop",
            "station_id": "the station a stop belongs to (its own id for a bus stop), "
            "e.g. 'place-pktrm' for Park Street",
            "platform_name": "direction label of a platform, e.g. 'Alewife'",
            "lat": "",
            "lon": "",
            "location_type": "0 stop/platform, 1 station",
            "wheelchair_boarding": "1 accessible, 2 not accessible, 0 unknown",
            "municipality": "e.g. 'Boston', 'Cambridge', 'Somerville'",
            "vehicle_type": "same codes as route_type",
            "in_current_gtfs": "false for stops MBTA has since removed",
        },
    ),
    "dim_date": (
        "one row per calendar date",
        {
            "date": "",
            "year": "",
            "month": "",
            "day_of_week": "ISO 1 Monday .. 7 Sunday",
            "day_name": "'Monday'..'Sunday'",
            "is_weekend": "",
            "holiday_name": "",
            "is_holiday": "",
            "day_type": "'weekday', 'saturday', 'sunday' or 'holiday'",
        },
    ),
    "dim_time_bucket": (
        "one row per 15 minutes of the local Boston day (96 rows)",
        {
            "bucket": "0..95; bucket = hour*4 + minute/15",
            "bucket_start": "'HH:MM' text, e.g. '08:00'",
            "hour": "0..23",
            "period": "'early_morning' 00:00-05:59, 'morning' 06:00-06:59, 'am_peak' "
            "07:00-08:59, 'midday' 09:00-15:59, 'pm_peak' 16:00-18:29, 'evening' "
            "18:30-21:59, 'late_night' 22:00-23:59",
            "is_peak": "true in am_peak and pm_peak",
        },
    ),
    "dim_weather_hour": (
        "one row per hour of Boston weather (Open-Meteo)",
        {
            "hour_ts": "UTC hour",
            "local_date": "Boston date",
            "local_hour": "Boston hour 0..23",
            "temperature_c": "",
            "humidity_pct": "",
            "precipitation_mm": "",
            "rain_mm": "",
            "snowfall_cm": "",
            "snow_depth_m": "",
            "wind_speed_kmh": "",
            "wind_gusts_kmh": "",
            "weather_code": "",
            "condition": "'clear', 'cloudy', 'drizzle', 'rain', 'snow'",
            "is_snow": "true in hours with snow (use for 'snowy' / 'with snow')",
            "is_rain": "true in hours with rain or drizzle (use for 'rainy' / 'with rain')",
        },
    ),
    "mart_reliability_route_hour": (
        "measured reliability per route x day_type x 15-minute bucket over all loaded "
        "history (subway and light rail routes)",
        {
            "route_id": "joins dim_route",
            "day_type": "'weekday', 'saturday', 'sunday', 'holiday'",
            "time_bucket": "joins dim_time_bucket.bucket",
            "segments": "number of stop-to-stop trips measured (use as a weight)",
            "on_time_rate": "share 0..1 of segments with actual travel <= scheduled + 60 s",
            "travel_ratio_p50": "median actual / scheduled travel time (1.0 = as scheduled)",
            "travel_ratio_p90": "90th percentile actual / scheduled travel time",
            "avg_delay_seconds": "mean actual minus scheduled travel per segment, seconds",
            "arrivals": "number of arrivals measured (use as a weight)",
            "headway_cv": "stddev / mean of gaps between trains; higher = less regular",
            "headway_adherence": "share 0..1 of gaps <= 150% of scheduled",
            "bunching_events": "count of bunches (two trains too close)",
            "bunching_index": "bunching events per arrival, 0..1",
            "judged_trips": "",
            "ghost_trips": "scheduled trips that never ran",
            "canceled_trips": "",
            "ghost_rate": "share 0..1 of scheduled trips that never ran; may be null",
        },
    ),
    "mart_stop_reliability": (
        "wait-time reliability per platform x day_type x 15-minute bucket (rail stations; "
        "no route column)",
        {
            "stop_id": "platform id (a dim_stop row with location_type 0)",
            "station_id": "station id: join dim_stop ON dim_stop.stop_id = station_id to get "
            "the station name (location_type 1); group or filter by this for a station",
            "day_type": "'weekday', 'saturday', 'sunday', 'holiday'",
            "time_bucket": "joins dim_time_bucket.bucket",
            "arrivals": "number of arrivals measured (use as a weight)",
            "expected_wait_seconds": "THE average wait for a rider arriving at a random time "
            "(use this for 'average wait' or 'how long do I wait')",
            "headway_p50_seconds": "median gap between vehicles",
            "headway_p90_seconds": "90th percentile gap between vehicles",
            "wait_p50_seconds": "median wait (only when asked for the median)",
            "wait_p90_seconds": "90th percentile wait",
            "reliability_score": "share 0..1 of gaps <= 150% of scheduled",
        },
    ),
    "fact_bunching_event": (
        "one row per bunch: a vehicle arriving at a stop <= 25% of the scheduled gap after "
        "the previous one",
        {
            "mode": "'subway' (includes Green Line and Mattapan) or 'bus'",
            "service_date": "",
            "route_id": "e.g. 'Green-D'",
            "trunk_route_id": "'Green' for all Green branches, otherwise = route_id",
            "direction_id": "0 or 1",
            "stop_id": "",
            "station_id": "",
            "ts": "arrival time (timestamptz)",
            "time_bucket": "joins dim_time_bucket.bucket",
            "vehicles_involved": "",
            "headway_seconds": "actual gap; 0 = two vehicles arrived together",
            "scheduled_headway_seconds": "",
            "gap_before_seconds": "the gap before this bunch",
            "after_long_gap": "true when the bunch followed a long gap",
        },
    ),
    "fact_alert": (
        "one row per MBTA service alert",
        {
            "alert_id": "",
            "cause": "",
            "effect": "e.g. 'DELAY', 'SHUTTLE', 'SUSPENSION', 'ELEVATOR_CLOSURE'",
            "effect_detail": "",
            "severity": "0..10",
            "severity_level": "",
            "alert_lifecycle": "",
            "header_text": "",
            "created_ts": "",
            "closed_ts": "",
            "start_ts": "",
            "end_ts": "",
            "routes": "comma-separated route ids",
            "stops": "comma-separated stop ids",
            "facilities": "",
        },
    ),
    "fact_facility_outage": (
        "one row per elevator or escalator outage",
        {
            "alert_id": "",
            "facility_id": "",
            "facility_type": "'ELEVATOR' or 'ESCALATOR'",
            "facility_name": "",
            "stop_id": "",
            "station_id": "joins dim_stop.stop_id",
            "start_ts": "",
            "end_ts": "null while still out of service",
            "duration_hours": "",
        },
    ),
}

ALLOWED = frozenset(TABLES)

RULES = """\
Rules:
- Write ONE PostgreSQL SELECT (WITH ... SELECT is fine). Never write INSERT, UPDATE, DELETE, DDL,
  or more than one statement. Use only the tables above, always schema-qualified as gold.<table>.
- Show names, not only ids: join gold.dim_route for route names, gold.dim_stop for stop names.
- Stations: a station is the dim_stop row with location_type = 1, found by stop_name ILIKE.
  For station figures from mart_stop_reliability use its station_id column (never its stop_id,
  which is a platform), e.g. JOIN gold.dim_stop s ON s.stop_id = m.station_id, and combine
  the station's platforms in one weighted average.
- Never use AVG() on a rate, ratio, gap or wait across rows; always weight it:
  sum(x * segments) / sum(segments) for on_time_rate, travel_ratio_*, avg_delay_seconds, and
  sum(x * arrivals) / sum(arrivals) for headway_*, bunching_index, reliability_score, waits.
- When the question is by period, GROUP BY period only (not also by hour or bucket).
- "Rush hour"/"peak" means dim_time_bucket.is_peak; "morning rush" = period 'am_peak';
  "evening rush" = 'pm_peak'. A clock time maps to bucket = hour*4 + minute/15.
- Weekday questions use day_type = 'weekday' unless the user names another day type.
- Present rates as percentages rounded to 1 decimal (round((x*100)::numeric, 1)) and seconds
  as minutes rounded to 1 decimal when that reads better. Name output columns clearly.
- Add LIMIT 50 or less unless the answer is a single aggregate row.
- If the question cannot be answered from these tables (live arrivals, a personal trip,
  future predictions, fares, opinions, anything about users), do not write SQL.
"""


def schema_text() -> str:
    lines = []
    for table, (what, columns) in TABLES.items():
        lines.append(f"gold.{table}: {what}")
        for col, meaning in columns.items():
            lines.append(f"  - {col}" + (f": {meaning}" if meaning else ""))
    return "\n".join(lines)


def sql_prompt(coverage: str = "") -> str:
    head = (
        "You translate questions about Boston MBTA transit reliability into SQL for the "
        "TransitIQ Postgres database. The data is measured from MBTA open data.\n\n"
        "Tables:\n"
    )
    tail = (
        '\nReply with JSON only: {"sql": "<the query>"} or, when the question cannot be '
        'answered from these tables, {"sql": null, "reason": "<one short sentence>"}.'
    )
    cov = f"\nData coverage: {coverage}\n" if coverage else "\n"
    return head + schema_text() + "\n" + cov + RULES + tail


ANSWER_PROMPT = """\
You answer a rider's question about Boston MBTA reliability using ONLY the query result given.
Write 1-3 short sentences in plain English. Quote the key numbers from the result (rounded
sensibly). If the result is empty, say that the data has no rows for that and do not guess.
Do not mention SQL, tables or columns, and do not add facts that are not in the result.
Plain text only: no Markdown, LaTeX, dollar signs around numbers, backticks or bullet lists."""
