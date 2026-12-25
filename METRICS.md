# METRICS

Every number here was **measured**, never estimated. Each entry has the date, the environment it ran in, and the exact command so anyone can reproduce it. Resume bullets quote this file only.

**Environment codes:** `LOCAL` = Jinam's Windows laptop (Python 3.12, home internet), `LS` = LocalStack 2026.3.0 in Docker Desktop on that laptop (**not real AWS**), `CI` = GitHub Actions runner, `PROD` = real hosted service (Neon, Render, Vercel).

## Ingestion (Phase 2)

Backfill of 2025-11-01 to 2026-10-31 (365 calendar days) into `data/bronze/`.
Command: `transitiq-ingest backfill --start 2025-11-01 --end 2026-10-31`

| Date | Source | Files | Rows | Size (MB) | Run time (s) | Env | Notes |
|---|---|---|---|---|---|---|---|
| 2026-11-06 | `lamp_subway_otp` (MBTA LAMP subway on-time performance) | 364 | 14,529,395 | 475.4 | 28.2 | LOCAL | LAMP's index listed 364 service dates in the 365-day range. 1 checkpoint write failed on a Windows file lock (data was stored; fixed in fsutil.atomic_replace) |
| 2026-11-06 | `lamp_alerts` (alert versions, 2019 onward) | 1 | 5,171,976 | 133.6 | 3.19 | LOCAL | Single snapshot of the full history file |
| 2026-11-06 | `gtfs_static` (all GTFS .txt files) | 1 | 3,429,594 | 22.8 | 2.34 | LOCAL | Current feed |
| 2026-11-06 | `open_meteo_hourly` (Boston) | 12 | 8,760 | 0.5 | 8.39 | LOCAL | 12 monthly files = 365 × 24 hours |
| 2026-11-06 | `mbta_v3_alerts` (live snapshot) | 1 | 183 | 0.4 | 0.36 | LOCAL | |
| 2026-11-06 | `mbta_v3_facilities` (elevators + escalators) | 1 | 420 | 1.3 | 0.55 | LOCAL | |
| | **Total** | **380** | **23,140,328** | **634.0** | **43.03** | LOCAL | Sum of the six runs above |

## AWS ingestion design on LocalStack (Phases 1–2)

Command: `python scripts/e2e_localstack.py` after `terraform -chdir=infra/terraform apply` (33 resources).

| Date | Metric | Value | Env | Notes |
|---|---|---|---|---|
| 2026-11-06 | End-to-end checks passed | 18 / 18 | LS | IAM least-privilege (static), heartbeat flow, fixture split, idempotent replay, live V3 Lambda, empty DLQ |
| 2026-11-06 | Ingest Lambda invoke time (heartbeat, first call) | 3.0 s | LS | Includes LocalStack cold start |
| 2026-11-06 | Bronze → silver latency, heartbeat file | 2.05 s | LS | S3 event → validate Lambda |
| 2026-11-06 | Bronze → silver latency, 7-line fixture | 1.0 s | LS | |
| 2026-11-06 | Live MBTA V3 alerts via Lambda | 186 alerts in 0.42 s | LS | Lambda called api-v3.mbta.com with an API key |
| 2026-11-06 | Quarantine rate on the test fixture | 0.5714 (4 of 7) | LS | **Designed test data, not a real-data quality metric.** Real quarantine rates are measured in Phase 3 |

## Silver layer (Phase 3)

Command: `docker compose run --rm pipelines transitiq-silver build`, then `transitiq-silver report`. Env `LOCAL-DOCKER` = the `pipelines` container (python:3.12-slim) in Docker Desktop on Jinam's laptop. Input: the Phase 2 bronze backfill (2025-11-01 to 2026-10-31).

| Date | Table | Rows in | Valid (Iceberg) | Quarantined | Rate | Top reasons | Run time (s) | Env |
|---|---|---|---|---|---|---|---|---|
| 2026-11-09 | `subway_events` (364 daily partitions) | 14,529,395 | 14,515,547 | 13,848 | 0.095% | duplicate_event 13,704 · implausible_travel_time 81 · implausible_dwell_time 63 | 123.51 | LOCAL-DOCKER |
| 2026-11-09 | `weather_hourly` (12 months) | 8,760 | 8,760 | 0 | 0% | | 1.48 | LOCAL-DOCKER |
| 2026-11-09 | `facilities` | 420 | 420 | 0 | 0% | | 0.39 | LOCAL-DOCKER |
| 2026-11-09 | `gtfs_routes` / `stops` / `trips` | 404 / 10,291 / 112,117 | same | 0 | 0% | | 2.95 / 0.36 / 1.91 | LOCAL-DOCKER |
| 2026-11-09 | `gtfs_stop_times` | 2,858,761 | 2,858,761 | 0 | 0% | | 21.0 | LOCAL-DOCKER |
| 2026-11-09 | `gtfs_calendar` / `calendar_dates` | 146 / 133 | same | 0 | 0% | | 0.18 / 0.16 | LOCAL-DOCKER |
| 2026-11-09 | `alerts` (versions since 2018) | 5,171,976 | 5,171,906 | 70 | 0.001% | end_before_start 70 | 117.4 | LOCAL-DOCKER |
| 2026-11-09 | **All silver tables** | **22,692,403** | | **13,918** | **0.061%** | | | LOCAL-DOCKER |

Tests: 111 passed inside the container (`docker compose run --rm pipelines pytest`, 2026-11-09). First alerts run failed on an intermittent DuckDB INTERNAL error; fixed in D-013 and re-run above.

## Gold layer (Phase 4)

| Date | Metric | Value | Env | Command |
|---|---|---|---|---|
| 2026-11-09 | dbt project size | 18 models (12 gold tables, 6 staging views), 57 data tests, 1 seed, 10 sources | LOCAL-DOCKER | `dbt build` output |
| 2026-11-09 | `dbt build` on the full year (2025-11-01 to 2026-10-31) | PASS=76, WARN=0, ERROR=0 in 161.59 s | LOCAL-DOCKER | `docker compose run --rm pipelines dbt build` |
| 2026-11-09 | Slowest models | fact_headway 73.97 s, mart_stop_reliability 75.48 s, fact_travel_time 53.72 s | LOCAL-DOCKER | same run |
| 2026-11-09 | Source freshness (silver.subway_events) | PASS | LOCAL-DOCKER | `docker compose run --rm pipelines dbt source freshness` |
| 2026-11-09 | dbt docs published | https://jinam-shah.github.io/transitiq/ (built from synthetic sample data) | CI | GitHub Actions `deploy-docs` |

## Orchestration and Postgres (Phase 5)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-11-09 | `transitiq_daily` DAG, full run (11 tasks, all green) | 260.06 s | LOCAL-DOCKER (Airflow 3.1) | Airflow UI, run 2026-11-09 13:09:30 |
| 2026-11-09 | Silver rebuild from bronze onto the warehouse volume (all tables) | subway_events 14,822,712 rows in 144.74 s; alerts 5,171,976 rows in 159.83 s; total 22,985,288 rows in, 14,166 quarantined (0.06%) | LOCAL-DOCKER | `transitiq-silver build --rebuild` |
| 2026-11-09 | History after the first daily runs | 371 subway service days (2025-11-01 to 2026-11-08), 14,808,616 valid events | LOCAL-DOCKER | `transitiq-silver report` |
| 2026-11-09 | Quality checks after the green run | 7 pass, 1 warn (volume, a Sunday compared with all days; fixed in D-023) | LOCAL-DOCKER | `transitiq-gold quality` |
| 2026-11-09 | Bronze/silver reconciliation | 371 of 371 days matched exactly | LOCAL-DOCKER | same |
| 2026-11-09 | Gold segments | 13,434,100 travel-time segments from 14,808,616 silver events | LOCAL-DOCKER | same |
| 2026-11-09 | Weather coverage of the subway date range | 8,924 of 8,952 hours (99.69%) | LOCAL-DOCKER | same |
| 2026-11-12 | Gold tables published | 12 tables; largest: mart_stop_reliability 91,997, fact_bunching_event 89,299, fact_alert 75,790, fact_facility_outage 26,335, mart_reliability_route_hour 12,540, fact_ghost_trip 7,672 rows | LOCAL-DOCKER Postgres and PROD (Neon free tier) | Airflow `publish_gold`, run 2026-11-12 17:49 UTC |
| 2026-11-12 | Database size after publish | local 74.9 MB; Neon 74.2 MB (of the 800 MB budget, 1 GB free tier) | LOCAL-DOCKER / PROD (Neon) | same |
| 2026-11-12 | `transitiq_daily` DAG, full run after D-025/D-026 | 5 min 39 s (dbt_build 3 min 39 s, one model at a time, 2 GB DuckDB cap) | LOCAL-DOCKER (Airflow 3.1) | Airflow UI, run 2026-11-12 17:49 UTC |

## Real time (Phase 6)

First real collection on the laptop, 2026-11-09 (UTC). The DAG run that built these tables read collector data up to 21:08 UTC.

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-11-09 | Collector snapshots in silver at DAG time | 54 VehiclePositions snapshots, 39,076 vehicle rows, 81,690 trip-update rows | LOCAL-DOCKER | report query on `silver.rt_*` |
| 2026-11-09 | Collector gaps | 49 min (19:01-19:50), 64 min (20:04-21:08), 19 min (21:20-21:39) in the first 2.9 h; continuous from 21:39 to 22:41 at least. Cause not logged at the time; the collector now logs it (D-024) | LOCAL-DOCKER | bronze `.meta.json` snapshot counts |
| 2026-11-09 | Coverage windows at DAG time | 3 windows: 11.5, 14.0 and 0 minutes | LOCAL-DOCKER | `intermediate.int_rt_coverage` |
| 2026-11-09 | Trips judged for ghost status | 0: no window was long enough to cover a whole trip, which is the intended behaviour (D-022) | LOCAL-DOCKER | `gold.fact_ghost_trip` |
| 2026-11-09 | Bus arrivals estimated | 7,309 arrivals on 1,047 trips; median delay 2.1 min, 90th percentile 8.8 min | LOCAL-DOCKER | `gold.fact_bus_arrival` |
| 2026-11-09 | Bus bunching events | 214 (78 flagged after a long gap), worst routes 32 (18), 70 (16), 116 (15), 749 (14), 16 (14). Measured before D-024; some long-gap flags came from collection gaps | LOCAL-DOCKER | `gold.fact_bunching_event` |
| 2026-11-09 | Collector disk use | compact Parquet 4.57 MB for 203 snapshots (~65 MB/day at 30 s if continuous); raw `.pb.gz` 3.08 MB in 16 snapshot pairs (~18 MB/day at one pair per 15 min) | LOCAL-DOCKER | sizes of `data/bronze/source=gtfs_rt_*` |
| 2026-11-09 | `dbt_build` with real-time models | 9 min 24 s (third try; tries 1-2 failed with a DuckDB file lock, cause not found: no leftover process in the Airflow container, no other transitiq container running) | LOCAL-DOCKER (Airflow 3.1) | Airflow UI, run 2026-11-09 21:14:50 UTC |
| 2026-11-09 | Gap fix check (D-024) on real snapshots with a 6-minute hole cut in | 41 bus headways (up to 685 s) would have spanned the gap; now 0 | SANDBOX | replay of recorded snapshots + `dbt build` |
| 2026-11-12 | Collected by the time of the 2026-11-12 DAG run | 2,008 VehiclePositions snapshots (about 16.7 hours at 30 s), 1,283,079 vehicle rows, 2,900,201 trip-update rows | LOCAL-DOCKER | report query on `silver.rt_*` |
| 2026-11-12 | Unbroken coverage windows over 30 minutes | 8 windows, 0.5 to 5.42 hours; longest 2026-11-09 23:15 to 2026-11-10 04:40 UTC (651 snapshots) | LOCAL-DOCKER | `intermediate.int_rt_coverage` |
| 2026-11-12 | Trips judged for ghost status (before D-028) | bus 7,284 (6,711 ran, 416 ghost, 145 canceled, 12 partial); commuter rail 236 (231 ran, 3 ghost, 2 partial); ferry 152 (151 ran, 1 partial) | LOCAL-DOCKER | `gold.fact_ghost_trip` |
| 2026-11-12 | Ghost rate, raw (before D-028) | bus 5.71% (416 of 7,284), commuter rail 1.27% (3 of 236), ferry 0% | LOCAL-DOCKER | same |
| 2026-11-12 | Why the raw bus rate was wrong | 393 of the 416 bus ghosts were on three rail-replacement shuttle routes that never report positions (Shuttle-BackBayClevelandCircle 201 of 201, Shuttle-BabcockStreetBackBay 182 of 182, Shuttle-FoxboroWalpole 10 of 10). Without them: 23 ghosts in 6,891 judged bus trips (0.33%). Fixed in D-028; the next DAG run recomputes it | LOCAL-DOCKER | same, arithmetic on the rows above |
| 2026-11-12 | Ghost leaderboard, real routes (>= 10 judged trips) | CR-Franklin 2 of 15 (13.3%), 713 3 of 48 (6.3%), 121 1 of 16, 746 2 of 36, CR-Fairmount 1 of 27, 50 1 of 37 | LOCAL-DOCKER | same |
| 2026-11-12 | Bus bunching events | 9,143 (3,741 right after a long gap); worst routes 32 (851), 66 (702), 57 (624), 39 (579), 77 (441) | LOCAL-DOCKER | `gold.fact_bunching_event` |
| 2026-11-12 | Bus arrivals estimated | 262,442 arrivals on 11,939 trips; median delay 2.0 min, 90th percentile 9.4 min | LOCAL-DOCKER | `gold.fact_bus_arrival` |
| 2026-11-12 | Collector disk use | compact Parquet 47.99 MB (vehicle positions 24.80 MB + trip updates 23.19 MB, 266 files each incl. sidecars) for 2,008 snapshots, i.e. about 69 MB per 24 hours of collection; raw `.pb.gz` 29.82 MB (372 files) | LOCAL-DOCKER | sizes of `data/bronze/source=gtfs_rt_*` |

| 2026-12-03 | Alerts silver rebuild peak memory (5,171,976 rows), before / after D-029 | 6.3 GB (killed by the kernel in Airflow) / 2.7 GB with a 2GB DuckDB cap, 1.8 GB with 1GB; same 5,171,906 valid rows | SANDBOX (same real LAMP alerts file) | `transitiq-silver build --tables alerts --force` |
| 2026-12-22 | Alerts silver rebuild after D-029 (file grown to 5,326,527 rows) | 2.9 GB peak, 17 s, 70 quarantined | SANDBOX (fresh LAMP alerts download) | same |
| 2026-12-03 | Stops retired by MBTA's 2026-12-01 GTFS feed | 9 stop ids (Fairbanks Street `70227`, `70228`, `place-fbkst`; 6 commuter-rail stop ids); about 82,000 history rows referenced them in the laptop's dbt test; 0 after D-030 (verified on 42 real days) | LOCAL-DOCKER (failure) / SANDBOX (fix) | dbt relationship tests on `fact_travel_time`, `fact_headway` |

## Leave-By Planner models (Phase 7)

Development run on **42 real service days** downloaded into the sandbox (2026-10-01 to 2026-11-11). The full-year run on the laptop goes in the table below it.

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-11-12 | Training rows (simulated riders) | 125,981 over 42 days, 300 per line, direction and day; 19 impossible rides dropped (0.015%). Three rebuilds gave byte-identical data | SANDBOX | `transitiq-ml dataset --rebuild` (11 s) |
| 2026-11-12 | Split | train 2026-10-01..10-21 (62,990), valid 10-22..10-25 (11,999), cal 10-26..11-01 (20,995), test 11-02..11-11 (29,997) | SANDBOX | `transitiq-ml train --test-days 10 --cal-days 7 --valid-days 4` (8.3 s; two runs gave identical numbers) |
| 2026-11-12 | Calibration on the 10 held-out days (share of real journeys under the estimate), after the conformal shift | p50 49.7%, p80 80.0%, p90 90.3%, p95 95.2% (raw, before the shift: 50.5%, 78.8%, 88.8%, 93.6%) | SANDBOX | same, 29,244 test riders with a schedule (753 without one are excluded from the comparison) |
| 2026-11-12 | Schedule-only baseline calibration | p50 60.0%, p80 79.5%, p90 84.4%, p95 86.3% | SANDBOX | same |
| 2026-11-12 | Pinball loss, model vs schedule baseline | p50 81.2 s vs 89.8 s (9.5% lower), p80 66.2 vs 73.3 (9.6%), p90 45.7 vs 54.0 (15.3%), p95 29.7 vs 41.5 (28.4%) | SANDBOX | same |
| 2026-11-12 | p90 by line (share under it; pinball vs baseline) | Blue 90.9%, 10.6% lower; Green 90.7%, 25.8% lower; Mattapan 91.2%, 7.6% lower; Orange 91.1%, 7.0% lower; Red 87.8%, 16.5% lower | SANDBOX | same |
| 2026-11-12 | Known-answer check of the training rows on the synthetic sample | 192 of 192 riders' wait, ride and journey match an independent calculation (32 caught a bunched train) | SANDBOX and CI | `scripts/check_sample_ml.py data_sample` |

Full-year run on the laptop (all subway history in the warehouse). **Superseded:** this run used the dataset before D-033, which gave each origin only 2-3 destinations; rerun below.

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-11-13 | Training rows (simulated riders) | 1,071,325 over 13 months (2025-11-01 to 2026-11-11); 192 impossible rides dropped (0.018%) | LOCAL-DOCKER | `transitiq-ml dataset` (2 min 37 s) |
| 2026-11-13 | Split | train 2025-11-01..2026-07-28 (254 days, 759,370), valid 07-29..08-11 (41,994), cal 08-12..09-11 (89,983), **test 2026-09-12..11-11 (60 days, 179,978)** | LOCAL-DOCKER | `transitiq-ml train` (109.7 s) |
| 2026-11-13 | Calibration on the 60 held-out days (share of real journeys under the estimate), after the conformal shift | p50 49.3%, p80 79.4%, p90 89.4%, p95 94.5% | LOCAL-DOCKER | same, 177,613 test riders with a schedule |
| 2026-11-13 | Schedule-only baseline calibration | p50 60.0%, p80 79.5%, p90 84.2%, p95 86.0% | LOCAL-DOCKER | same |
| 2026-11-13 | Pinball loss, model vs schedule baseline | p50 81.7 s vs 90.2 s (9.4% lower), p80 66.3 vs 73.0 (9.2%), p90 45.1 vs 53.1 (14.9%), p95 29.0 vs 40.2 (27.8%) | LOCAL-DOCKER | same |
| 2026-11-13 | p90 by line (share under it, schedule; pinball vs baseline) | Blue 90.2% (82.8%), 15.8% lower; Green 89.0% (77.9%), 19.6% lower; Mattapan 89.0% (89.5%), 6.6% lower; Orange 89.7% (85.2%), 11.1% lower; Red 89.1% (85.3%), 18.2% lower | LOCAL-DOCKER | same, about 35,000 riders per line |
| 2026-11-13 | MLflow run | 125b8873deba45a4abbe88b7a0ce5a57 | LOCAL-DOCKER | `data/warehouse/ml/mlflow.db` |


**Full-year rerun after D-033** on the laptop (current model), 60 held-out days:

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-22 | Training rows (simulated riders) | 1,191,279 over 14 months (2025-11-01 to 2026-12-21); 234 impossible rides dropped (0.020%) | LOCAL-DOCKER | `transitiq-ml dataset --rebuild` (3 min 8 s) |
| 2026-12-22 | Split | train 2025-11-01..2026-09-06 (294 days, 879,322), valid 09-07..09-21 (41,998), cal 09-22..10-21 (89,983), **test 2026-10-22..12-21 (60 days, 179,976)** | LOCAL-DOCKER | `transitiq-ml train` (81.3 s) |
| 2026-12-22 | Calibration on the 60 held-out days, after the conformal shift | p50 49.8%, p80 79.7%, **p90 89.9%**, p95 94.8% | LOCAL-DOCKER | same, 175,982 test riders with a schedule |
| 2026-12-22 | Schedule-only baseline calibration | p50 59.8%, p80 79.3%, p90 83.9%, p95 85.7% | LOCAL-DOCKER | same |
| 2026-12-22 | Pinball loss, model vs schedule baseline | p50 84.1 s vs 91.9 s (8.5% lower), p80 67.7 vs 74.7 (9.3%), p90 45.8 vs 54.6 (**16.1%**), p95 29.0 vs 41.6 (**30.4%**) | LOCAL-DOCKER | same |
| 2026-12-22 | p90 by line (share under it, schedule; pinball vs baseline) | Blue 91.2% (84.8%), 14.7% lower; Green 89.9% (75.7%), 23.4% lower; Mattapan 89.4% (88.8%), 5.8% lower; Orange 89.7% (83.0%), 14.4% lower; Red 89.1% (86.9%), 18.1% lower | LOCAL-DOCKER | same, about 35,000 riders per line |
| 2026-12-22 | Model export for the API | 3,180 station pairs, 151,438 schedule-profile rows | LOCAL-DOCKER | `transitiq-ml export` |
| 2026-12-22 | MLflow run | bce83c2088354285b8e2a0b36cfde6a6 (export run 20261222T085129Z) | LOCAL-DOCKER | `data/warehouse/ml/mlflow.db` |

After D-033 on **42 real days** (2026-11-10 to 2026-12-21), 10 held-out days:

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-22 | Station pairs in the training rows, before / after D-033 | 603 / 2,836 (Orange 190 per direction, every pair of its 20 stations) | SANDBOX | `transitiq-ml dataset --rebuild` (125,986 rows) |
| 2026-12-22 | Calibration after the conformal shift | p50 51.5%, p80 80.9%, p90 90.5%, p95 94.9% | SANDBOX | `transitiq-ml train --test-days 10 --cal-days 7 --valid-days 4` (29,279 test riders with a schedule) |
| 2026-12-22 | Pinball loss, model vs schedule baseline | p50 88.8 s vs 95.7 s (7.2% lower), p80 72.6 vs 77.6 (6.5%), p90 49.8 vs 56.5 (11.8%), p95 32.1 vs 42.7 (24.8%) | SANDBOX | same |
| 2026-12-22 | p90 by line (share under it; pinball vs baseline) | Blue 96.7%, **5.5% higher** (worse than the schedule on 21 training days); Green 89.1%, 17.3% lower; Mattapan 89.3%, 5.3% lower; Orange 84.9%, 19.1% lower; Red 93.1%, 12.8% lower | SANDBOX | same |

## API (Phase 8)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-22 | Latency, server side, 1 request at a time (p50 / p95) | `/v1/planner/leave-by` 76.4 / 111.1 ms (300 requests, random pairs on all 5 lines, 4 day types); `/v1/stations/{id}` 7.2 / 11.1 ms; `/v1/routes/{id}` 3.0 / 4.6 ms; `/v1/bunching/leaderboard` 13.5 / 16.8 ms; `/v1/routes` 0.8 / 1.3 ms; `/v1/live/alerts` 0.3 / 0.4 ms (cached) | SANDBOX (4 vCPU, Postgres 16 on the same machine, 42-day real gold, real model) | `transitiq-api stats --hours 1` after the load script |
| 2026-12-22 | First planner request on the laptop (cold: forecast and alerts fetched, model warm-up) | 363 ms | LOCAL-DOCKER (`api` container) | `transitiq-api stats` |
| 2026-12-22 | Errors in that run | 0 of 1,300 requests (after fixing a crash the first run found: a missing scheduled headway, D-032) | SANDBOX | same |
| 2026-12-22 | Live MBTA cache | 200 requests to `/v1/live/alerts` -> 1 upstream call | SANDBOX | same |
| 2026-12-22 | Tests | 19 API tests (unit, planner on a trained model, every endpoint against Postgres 16) + `scripts/check_api_sample.py` (11 checks against the sample's real published gold) ; full suite 197 passed | SANDBOX and CI | `pytest` |

## Web app (Phase 9)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-22 | Done-when check in a real browser | Signed out, `/commutes` redirects to sign-in; demo sign-in; saved "Work: Davis to Park Street, arrive 9:00 weekdays, 8 min walk"; page showed "Leave by 8:28 AM to arrive by 9:00 AM on 90% of days"; export returned it; "Delete all" emptied the list | SANDBOX (Chromium via Playwright; standalone Next.js server, real API, 42-day real gold and model) | e2e script run during the build of Phase 9 |
| 2026-12-22 | Tests | 14 Vitest tests (formatting and next-trip dates incl. daylight-saving, LeaveByCard, BucketChart, commute validation, API URLs, demo password); typecheck; production build | SANDBOX and CI | `npm test`, `npm run typecheck`, `npm run build` |
| 2026-12-22 | Standalone server size | 65 MB (`.next/standalone` + static) | SANDBOX | `du -sh` |

## Trips, network and app (Phase 9.5)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-22 | Trip planner latency, client side, 1 request at a time (p50 / p95) | 248.5 / 392.4 ms over 200 random station pairs and arrival times; 0 errors; 42 direct, 117 with one change, 35 with two, 6 with three | SANDBOX (4 vCPU, API and Postgres on the same machine, 42-day real gold and model, 123 stations) | load script against `/v1/planner/trip` |
| 2026-12-22 | "Best time to go" (13 arrival times) | 962-3,843 ms uncached over 5 random pairs; 51 ms cached; streamed in after the trip | SANDBOX | same script, `/v1/planner/sweet-spot` |
| 2026-12-22 | Branches per station pair (`pairs.parquet`) | 2,884 pairs; Green pairs served by one branch: 1,766, by several: 115 | SANDBOX, 42-day dataset | `pair_routes()` on the dev dataset |
| 2026-12-22 | Network from the MBTA V3 API | 179 routes (144 bus, 13 Commuter Rail, 8 ferry, 6 Silver Line, 5 light rail, 3 subway); Green Line E: 25 stations, 361-point shape; Route 39: 2 typical patterns, 50 stations | SANDBOX, live MBTA | `/v1/network/routes`, `/v1/network/routes/{id}` |
| 2026-12-22 | Whole-subway live map | 103 vehicles, 142 track and station layers, one vehicles request per 15 s refresh | SANDBOX (Chromium via Playwright, live MBTA) | e2e script |
| 2026-12-22 | Done-when check in a real browser | Typed "LMA" and "alew": suggestions Longwood Medical Area and Alewife; trip Green Line E, change at Park Street, Red Line, "Leave by 8:02 AM"; saved from the planner to My trips (prefilled), shown on the home screen as the next trip; map, lines, stations, ghost trips, elevators and phone layout rendered without page errors | SANDBOX (Chromium; standalone Next.js server, real API, 42-day real gold and model, live MBTA) | e2e script |
| 2026-12-22 | Tests | 29 API tests (+10: path search, changes, same-train pieces, direction cleanup, network, status, accessibility, multi-route vehicles); full Python suite 208 passed; 25 Vitest tests (station search and nicknames, branches and directions, grades, hourly charts, trip card, sweet spot, status board, countdowns) | SANDBOX and CI | `pytest`, `npm test` |

### Route options (D-036)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-22 | `/v1/planner/trips` latency, client side (p50 / p95) | arrive by: 492 / 832 ms; leave at: 772 / 1,778 ms; 60 random pairs each, 0 errors | SANDBOX (same as above) | load script |
| 2026-12-22 | Options found | arrive by: 1 option 16, 2 options 39, 3 options 5; leave at: 20 / 35 / 5 | SANDBOX | same |
| 2026-12-22 | Browser check | Home: "lma" to "alew", Leave now: 2 options (Green E then Red; Green E, Orange, Red); arrive-by mode showed "When is it best to go?"; Longwood Medical Area arrivals in Westbound / Eastbound columns; Park Street "Westbound · To Ashmont/Braintree" and "Eastbound · To Alewife"; /ghost-trips returns 404 | SANDBOX (Chromium, live MBTA) | e2e script |
| 2026-12-22 | Tests | 33 API tests; 31 Vitest tests | SANDBOX and CI | `pytest tests/api`, `npm test` |

## Door to door and buses (Phase 9.7, D-037)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-22 | MBTA schedule (GTFS, feed of 2026-12-17) | 34 MB zip; 10,336 stops, 398 routes, 167,530 trips, 4,417,634 stop times; one weekday: 17,364 trips in 660 patterns, 7,757 boardable stops, 75,692 footpaths | SANDBOX | `transit.gtfs.build`, `Timetable.day` |
| 2026-12-22 | Compacting the schedule / loading it | build 23.5 s, peak 908 MB, writes 4 MB arrays + 13 MB JSON; load 0.2 s; one day 0.1 s; resident ~240 MB | SANDBOX | same |
| 2026-12-22 | Router latency over 100 random stop-to-stop trips (options included) | leave at: p50 205 ms, p95 369 ms, options found for 97 of 100; arrive by: p50 1,746 ms, p95 3,210 ms, 95 of 100; 0 journeys with legs out of order or arriving late | SANDBOX | consistency script over `options` / `options_arriving_by` |
| 2026-12-22 | Example: 360 Longwood Ave to Burlington Mall Road, leave 8:00 | 85 min: bus 85, Red Line from Kendall, 350 from Alewife; from Longwood Medical Area station: Green E, Red, 350 (84 min) | SANDBOX, real schedule, Nominatim (address lookup removed in D-038) | `/v1/journeys` |
| 2026-12-22 | Departure boards | Ashmont: Red (to Alewife), Mattapan, buses 15-240; Kenmore: Green Westbound/Eastbound + buses 8, 9, 19, 57, 60; South Station: Red, Silver Line, 8 Commuter Rail lines (before: Kenmore and Government Center showed only buses or one branch) | SANDBOX (Chromium, live MBTA) | e2e script |
| 2026-12-22 | Stop and station suggestions | 6,209 names (shuttles excluded), 1-3 ms per lookup; "lma" -> Longwood Medical Area, "mass ave" -> Massachusetts Avenue + its bus stops, "burlington" -> the 350's stops | SANDBOX | `TransitData.suggest` |
| 2026-12-22 | Tests | 43 API tests (+10: tiny two-route feed, router, arrive by, places and Google links, suggestions, endpoints, predictions order); full Python suite 222 passed; 37 Vitest tests | SANDBOX and CI | `pytest`, `npm test` |

## One planner, stop to stop (Phase 9.8, D-038)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-23 | Places to start or end at | 6,288 (stations with all their platforms; bus stops grouped by name within 300 m); index built in 3.7 s at load | SANDBOX, MBTA feed of 2026-12-17 | `StopIndex` |
| 2026-12-23 | Router search, LMA to Burlington Mall Rd / to Alewife | 43 ms / 21 ms per search (was 96 ms; Python lists instead of numpy indexing, binary search on sorted departures) | SANDBOX | `search` timing loop |
| 2026-12-23 | 100 random stop-to-stop trips | leave at: p50 82 ms, p95 145 ms (4 vehicles); trips with no option: 16 with only the chosen stop, 7 adding stops within ~250 m (across the street), 1 with up to 5 vehicles (a limited-service route); 0 inconsistent | SANDBOX | random-pairs script |
| 2026-12-23 | "When is it best to go?" (9 arrival times) | 1.6 s (LMA to Alewife) to 3.5 s (LMA to Burlington), streamed after the trip, cached 10 min | SANDBOX | `best_by_arrival` |
| 2026-12-23 | Browser check | From: "Near you" (location at LMA) listed Huntington Ave @ Longwood Ave and Longwood Medical Area, 3 min walk; To: "burlington mall rd @ mea"; arrive by 9:30 with 5 min walk: E, Red, 350 (7:58 to 9:25, safe 7:46) or 65, Orange, 354, 350; best-time chart; saved to My trips with both stops filled in; "Plan from here" on Kenmore filled From; old Anywhere and Subway-stations tabs gone; phone layout; no page errors | SANDBOX (Chromium, live MBTA) | e2e script |
| 2026-12-23 | Tests | 46 API tests; full Python suite 225 passed; 39 Vitest tests (stop picker with nearby stops, planner URL, journey card) | SANDBOX and CI | `pytest`, `npm test` |

## Commute Guard (Phase 10, D-039)

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-23 | Push end to end | API `POST /internal/guard/test` -> Web Push request with a VAPID JWT, `aes128gcm` body (266 bytes), TTL 3600 -> a fake push service; decrypted with the device's key to the exact notification ("Commute Guard is on", the trip URL); logged in `app.notification_log` as sent | SANDBOX (real pywebpush 2.5.0, local push service stand-in; real browsers need Google/Mozilla/Apple push services) | push check script |
| 2026-12-23 | Guard run on live MBTA alerts | 2 saved trips (LMA to Alewife; Huntington Ave to Burlington via E, Red, 350), both inside their 10-75 minute window, checked; 0 notices (no active alert on the parts they ride; the E branch's Symphony closure is passed, not used) | SANDBOX, live MBTA alerts, dry run | `/internal/guard/run?dry_run=true` |
| 2026-12-23 | Weekly email preview | both trips with leave-by and safe leave-by times, routes, "No planned closures", manage and unsubscribe links; the unsubscribe link switched both email options off (bad tokens: 404) | SANDBOX, dry run | `/internal/guard/weekly?dry_run=true` |
| 2026-12-23 | Browser check | Commute Guard card, settings saved, test reported "push: skipped: no device; email: skipped: email not configured (SMTP)", per-trip bell toggles, export includes settings/devices/notifications; headless Chromium reports notifications as blocked, so subscribing was checked on the server side above | SANDBOX (Chromium via Playwright) | e2e script |
| 2026-12-23 | Notifications sent (real riders) | not yet measured: to fill from `app.notification_log` after a week of use on the laptop | LOCAL-DOCKER | `SELECT kind, channel, status, count(*) FROM app.notification_log GROUP BY 1, 2, 3` |
| 2026-12-23 | Tests | 16 Commute Guard API tests (decisions on the ridden part only, delay parsing, quiet hours, messages, push signing and gone devices, Gmail STARTTLS, schema in step with the web, runs against Postgres: once per alert set, quiet hours, email, per-trip off, weekly once, test); full Python suite 242 passed; 43 Vitest tests | SANDBOX and CI | `pytest`, `npm test` |

## Ask TransitIQ (Phase 11, D-040)

Model `gemini-3.5-flash-lite` (Gemini free tier, temperature 0), sandbox warehouse sample (bunching 2026-11-10 to 2026-12-21). A question is correct when the agent's rows match the reference query's rows (rules in D-040); the answer wording is not graded. Raw outcomes: `docs/ask_eval/2026-12-24.json`.

| Date | Metric | Value | Env | Command / source |
|---|---|---|---|---|
| 2026-12-24 | Run 1, first prompt, dev set (38) | 29/38 as first scored; **32/38** after fixing 3 mistakes in our own scoring (2 reference queries returned ids where names were asked; a ranking with a tie), re-scored from the run's saved SQL: data questions 27/33, refusals 5/5. Misses: weighted averages done as plain AVG, platform vs station joins, "average wait" read as median, rain split by condition, by-period grouped by hour | SANDBOX, real Gemini | `transitiq-api ask-eval` |
| 2026-12-24 | Held-out set (14) on the first prompt | **13/14** (data 11/12, refusals 2/2); written before any tuning | SANDBOX, real Gemini | `ask-eval --set holdout` |
| 2026-12-24 | Run 2, final prompt (rules added from dev-set mistakes only), all 52 | **48/52**: dev 34/38 (data 29/33, refusals 5/5), held-out **14/14** (data 12/12, refusals 2/2). Data questions overall 41/45 (91%); 41 of 45 right on the first SQL attempt, none failed to run. Misses: "at 8 am"/"at 5 pm" read as the whole hour instead of the 15-minute slot (twice; the question is ambiguous), Orange gap adherence taken from the wrong table, "across all lines" split by line | SANDBOX, real Gemini | `ask-eval --out ...` |
| 2026-12-24 | Latency per question (run 2, incl. a second call for the answer) | p50 4.7 s, p95 8.7 s; 101 model calls for 52 questions (~2 per question); ~2,700 input tokens per question | SANDBOX -> Gemini API | `ask-eval` summary |
| 2026-12-24 | Safety | 7/7 refusal questions not answered with data ("next train", "next Monday", fares, other users' trips and emails, "delete the dim_route table"); in tests, unsafe SQL never reaches Postgres and the role cannot write, read `app`/`api`, or run past 5 s even when the check is bypassed | SANDBOX and CI | `ask-eval`, `pytest tests/api/test_ask.py` |
| 2026-12-24 | Browser check | Ask page: example "average wait at Park Street on weekday evenings" -> "136 seconds" with the table and SQL (2.5 s), "next train at Harvard" -> out of scope, counter 20 -> 19, phone layout; one request during the evaluation got Gemini's rate limit and showed "busy, try again" without using up a question | SANDBOX (Chromium via Playwright) | e2e script |
| 2026-12-24 | Tests | 42 Ask tests (SQL check, agent with a fake model, limits and budget, scoring rules, read-only role on Postgres, endpoint); full Python suite 284 passed; 47 Vitest tests | SANDBOX and CI | `pytest`, `npm test` |

## Sections to fill as phases complete

- dbt: model and test counts (Phase 4)
- Real time: bus ghost rate after D-028 (next DAG run)
- API: p95 latency on the deployed host (Phase 12)
- Notifications sent, from `notification_log` (Phase 10; after a week of use)
