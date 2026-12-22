-- Minimal gold tables with the exact columns `transitiq-gold publish` writes (D-018), for
-- API tests. scripts/check_api_sample.py checks the API against the real published sample.
DROP SCHEMA IF EXISTS gold CASCADE;
CREATE SCHEMA gold;
CREATE TABLE gold.publish_log (table_name text, rows bigint, published_at timestamptz, source text);
INSERT INTO gold.publish_log VALUES ('dim_route', 4, '2026-12-01 10:00+00', 'test');
CREATE TABLE gold.dim_route (route_id text PRIMARY KEY, route_name text, route_short_name text,
    route_type integer, mode text, color text, line_id text, route_sort_order integer);
INSERT INTO gold.dim_route VALUES
    ('Red', 'Red Line', NULL, 1, 'subway', '#DA291C', 'line-Red', 10010),
    ('Orange', 'Orange Line', NULL, 1, 'subway', '#ED8B00', 'line-Orange', 10020),
    ('32', 'Wolcott Square', '32', 3, 'bus', '#FFC72C', 'line-32', 50320),
    ('66', 'Harvard Square', '66', 3, 'bus', '#FFC72C', 'line-66', 50660);
CREATE TABLE gold.dim_stop (stop_id text PRIMARY KEY, stop_name text, parent_station text,
    station_id text, platform_name text, lat double precision, lon double precision,
    location_type integer, wheelchair_boarding integer, municipality text, vehicle_type integer,
    in_current_gtfs boolean);
INSERT INTO gold.dim_stop VALUES
    ('s0', 'Alpha', NULL, 's0', NULL, 42.3, -71.1, 1, 1, 'Boston', NULL, true),
    ('s1', 'Beta Park', NULL, 's1', NULL, 42.31, -71.1, 1, 1, 'Boston', NULL, true),
    ('s2', 'Gamma Park', NULL, 's2', NULL, 42.32, -71.1, 1, 2, 'Cambridge', NULL, false),
    ('s1-01', 'Beta Park', 's1', 's1', 'Northbound', 42.31, -71.1, 0, 1, 'Boston', 1, true);
CREATE TABLE gold.dim_date (date date PRIMARY KEY, year integer, month integer,
    day_of_week integer, day_name text, is_weekend boolean, holiday_name text,
    is_holiday boolean, day_type text);
INSERT INTO gold.dim_date VALUES
    ('2026-12-24', 2026, 12, 4, 'Thursday', false, NULL, false, 'weekday'),
    ('2026-12-25', 2026, 12, 5, 'Friday', false, 'Christmas Day', true, 'holiday');
CREATE TABLE gold.dim_time_bucket (bucket integer PRIMARY KEY, bucket_start text, hour integer,
    period text, is_peak boolean);
INSERT INTO gold.dim_time_bucket
SELECT b, lpad((b / 4)::text, 2, '0') || ':' || lpad(((b % 4) * 15)::text, 2, '0'), b / 4,
       'x', false FROM generate_series(0, 95) AS b;
CREATE TABLE gold.mart_reliability_route_hour (route_id text, day_type text, time_bucket integer,
    segments bigint, on_time_rate double precision, travel_ratio_p50 double precision,
    travel_ratio_p90 double precision, avg_delay_seconds double precision, arrivals bigint,
    headway_cv double precision, headway_adherence double precision, bunching_events bigint,
    bunching_index double precision, judged_trips bigint, ghost_trips bigint,
    canceled_trips bigint, ghost_rate double precision);
INSERT INTO gold.mart_reliability_route_hour VALUES
    ('Red', 'weekday', 32, 100, 0.9, 1.0, 1.2, 10, 50, 0.3, 0.8, 2, 0.04, 0, 0, 0, NULL),
    ('Red', 'weekday', 33, 300, 0.7, 1.1, 1.5, 30, 150, 0.4, 0.6, 6, 0.04, 0, 0, 0, NULL),
    ('32', 'weekday', 32, 0, NULL, NULL, NULL, NULL, 40, 0.5, NULL, 5, 0.1, 10, 2, 1, 0.2);
CREATE TABLE gold.mart_stop_reliability (stop_id text, station_id text, day_type text,
    time_bucket integer, arrivals bigint, expected_wait_seconds double precision,
    headway_p50_seconds double precision, headway_p90_seconds double precision,
    wait_p50_seconds double precision, wait_p90_seconds double precision,
    reliability_score double precision);
INSERT INTO gold.mart_stop_reliability VALUES
    ('s1-01', 's1', 'weekday', 32, 10, 200, 360, 600, 180, 500, 0.8),
    ('s1-02', 's1', 'weekday', 32, 30, 100, 300, 500, 150, 400, 0.9);
CREATE TABLE gold.fact_ghost_trip (service_date date, trip_id text, route_id text,
    route_type integer, direction_id integer, scheduled_start_ts timestamptz,
    scheduled_end_ts timestamptz, time_bucket integer, status text, was_predicted boolean,
    snapshots_seen integer, first_seen_ts timestamptz, last_seen_ts timestamptz,
    max_stop_sequence_seen integer, max_stop_sequence_scheduled integer);
INSERT INTO gold.fact_ghost_trip (service_date, trip_id, route_id, route_type, status)
SELECT date '2026-12-01', '32-' || i, '32', 3, CASE WHEN i < 3 THEN 'ghost' ELSE 'ran' END
FROM generate_series(1, 12) AS i
UNION ALL
SELECT date '2026-12-02', '66-' || i, '66', 3, CASE WHEN i = 1 THEN 'ghost' WHEN i = 2 THEN 'canceled'
                                             ELSE 'ran' END
FROM generate_series(1, 20) AS i;
CREATE TABLE gold.fact_bunching_event (mode text, service_date date, route_id text,
    trunk_route_id text, direction_id integer, stop_id text, station_id text, ts timestamptz,
    time_bucket integer, vehicles_involved integer, headway_seconds bigint,
    scheduled_headway_seconds bigint, gap_before_seconds bigint, after_long_gap boolean);
INSERT INTO gold.fact_bunching_event (mode, route_id, ts, after_long_gap)
SELECT 'bus', CASE WHEN i % 3 = 0 THEN '66' ELSE '32' END,
       timestamptz '2026-12-10 12:00+00' - make_interval(days => i), i % 2 = 0
FROM generate_series(0, 59) AS i;
CREATE TABLE gold.fact_facility_outage (alert_id bigint, facility_id text, facility_type text,
    facility_name text, stop_id text, station_id text, start_ts timestamptz, end_ts timestamptz,
    duration_hours double precision);
INSERT INTO gold.fact_facility_outage VALUES
    (1, 'f1', 'elevator', 'Beta Park elevator', 's1-01', 's1', '2026-12-09 08:00+00', NULL, NULL),
    (2, 'f2', 'escalator', 'Beta Park escalator', 's1-01', 's1', '2026-12-01 08:00+00',
     '2026-12-01 12:00+00', 4);
