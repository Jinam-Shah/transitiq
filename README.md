# TransitIQ

**Boston transit reliability, measured, not scheduled.** TransitIQ tells MBTA riders when the train *actually* comes, gives each rider a "leave by" time they can trust, and surfaces problems the official apps don't show: ghost trips, bus bunching, and elevator outages.

> **Status:** Phase 11 (Ask TransitIQ: plain-English questions about the reliability data, answered with the numbers and the SQL behind them; Commute Guard: push notifications and email when a saved trip is disrupted, and a weekly email; one stop-to-stop planner on the whole network, buses included; bus pages; station departure boards; live line status, step-free warnings, network map, line report cards, installable app).
>
> **dbt docs:** https://jinam-shah.github.io/transitiq/ (schema, lineage and tests; row counts there come from a small synthetic sample, not real data).

## Where it runs

This table is kept honest as the project grows. "LocalStack" means an AWS emulator in Docker on the laptop or CI runner, **not real AWS**.

| Part | Runs on | Status |
|---|---|---|
| AWS ingestion design (S3, Lambda, EventBridge, SQS, IAM) | LocalStack (free Hobby plan) in Docker, locally and in CI. **Not real AWS.** | Deployed by Terraform and tested end to end (Phase 1) |
| Postgres (app DB + Airflow metadata) | Local Docker | Container starts (Phase 0) |
| Airflow orchestration | Local Docker (`airflow standalone`) | Container starts (Phase 0) |
| Historical backfill into bronze (`transitiq-ingest`) | Python on the laptop, writing to `data/bronze/` (durable). See D-009. | Built (Phase 2) |
| Silver Iceberg tables (`transitiq-silver`) | `pipelines` / Airflow containers on the laptop (Linux; D-012), stored on the `warehouse` Docker volume (D-020) | Built (Phase 3) |
| dbt gold star schema (`dbt build`) | `pipelines` Docker container, DuckDB file `data/warehouse/transitiq.duckdb` | Built (Phase 4) |
| dbt docs | GitHub Pages, built in CI from synthetic sample data | Built (Phase 4) |
| Daily orchestration | Airflow 3.1 in local Docker (`transitiq_daily` DAG) | Built (Phase 5) |
| GTFS-Realtime collector | Local Docker `realtime` service, every 30 s while the laptop is on | Built (Phase 6) |
| Model training (`transitiq-ml`, weekly DAG `transitiq_weekly_ml`) | `pipelines` / Airflow containers on the laptop; models and MLflow store on the `warehouse` volume | Built (Phase 7) |
| Gold tables for the app | Local Docker Postgres always; **Neon free tier** when `NEON_DATABASE_URL` is set (`transitiq-gold publish`) | Built (Phase 5) |
| Backend API (`transitiq-api`, FastAPI) | Local Docker `api` service on port 8000 (Phase 8); Render free tier planned for Phase 12 | Built locally (Phase 8) |
| Trip router (MBTA schedule, RAPTOR) | Inside the `api` service; it downloads the MBTA GTFS feed daily into the `gtfs` Docker volume (D-037) | Built locally (Phase 9.7) |
| Frontend (`web/`, Next.js) | Local Docker `web` service on port 3000 (Phase 9); Vercel free tier planned for Phase 12 | Built locally (Phase 9) |
| Commute Guard checks and weekly email | Airflow DAGs `transitiq_commute_guard` (every 15 min) and `transitiq_weekly_digest` (Sundays 6 pm Boston) in local Docker, calling the `api` service; push via Web Push (VAPID), email via Gmail SMTP | Built locally (Phase 10) |
| Ask TransitIQ (questions in plain English) | Inside the `api` service, querying Postgres as the read-only `transitiq_ask` role; the question goes to **Google Gemini (free tier)**, the only outside AI service used | Built locally (Phase 11) |
| Scheduled production jobs | GitHub Actions schedules | Planned (Phase 12) |

## Repository layout

```
infra/       Terraform for the AWS design (run on LocalStack) + Docker init files
pipelines/   Ingestion and cleaning code, Airflow DAGs
dbt/         dbt project: staging -> intermediate -> marts (gold star schema)
ml/          Quantile regression models, calibration reports, MLflow
api/         FastAPI backend
web/         Next.js frontend
docs/        DECISIONS.md, DATA_SOURCES.md
scripts/     Helper scripts (smoke test, etc.)
tests/       Repo-level tests
METRICS.md   Every measured number, with date, environment, and command
```

## Local setup (Windows PowerShell)

**Prerequisites:** Git, Docker Desktop (WSL 2 backend), Python 3.12, and a free LocalStack account for an auth token.

```powershell
Copy-Item .env.example .env          # then paste your LOCALSTACK_AUTH_TOKEN into .env
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
docker compose up -d
python scripts\smoke_test.py
```

| Service | URL |
|---|---|
| LocalStack | http://localhost:4566/_localstack/health |
| Airflow UI | http://localhost:8080 (no login locally) |
| Postgres | `localhost:5433`, user/password from `.env` |

Stop everything with `docker compose down` (add `-v` to delete data volumes).

## Ingestion (Phase 2)

`transitiq-ingest` downloads raw data into `data/bronze/` with retries, checkpoints and immutable, versioned file names. Re-running is always safe. Sources, licenses and the bronze layout are in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

```powershell
pip install -r requirements-dev.txt                      # installs the transitiq-ingest command
transitiq-ingest backfill --start 2025-11-01 --end 2026-10-31
transitiq-ingest report
```

| Command | What it fetches |
|---|---|
| `transitiq-ingest lamp-subway --start … --end …` | MBTA LAMP subway on-time performance, one Parquet per day |
| `transitiq-ingest weather --start … --end …` | Open-Meteo hourly weather for Boston, one file per month |
| `transitiq-ingest lamp-alerts` | MBTA alerts history since 2019 (incl. elevator/escalator closures) |
| `transitiq-ingest gtfs-static` | Current MBTA GTFS schedule (skipped if unchanged) |
| `transitiq-ingest v3 alerts` / `v3 facilities` | Live MBTA V3 API snapshots |
| `transitiq-ingest report [--json]` | Files, rows, MB and days of history per source |

Every run writes `data/runs/<time>_<source>.json` (rows, bytes, duration, failures): the evidence behind METRICS.md.

## Silver layer (Phase 3)

`transitiq-silver` validates bronze into typed, deduplicated **Apache Iceberg** tables (PyIceberg, SQLite catalog in `data/warehouse/`). Rejected rows go to `data/quarantine/<table>/` with a reason. Every row carries lineage (`_source_file`, `_source_sha256`, `_loaded_at`). Re-runs skip unchanged inputs; replays never duplicate rows.

Runs in Docker because PyIceberg cannot yet handle Windows paths (D-012):

```powershell
docker compose build pipelines
docker compose run --rm pipelines transitiq-silver build
docker compose run --rm pipelines transitiq-silver report
docker compose run --rm pipelines pytest          # full test suite on Linux
```

| Table | From | Grain | Key rules (rejection reason) |
|---|---|---|---|
| `subway_events` | LAMP subway | one arrival/departure event; partitioned by `service_date` | duplicate_event, negative_duration, no_timestamps, implausible_travel/dwell_time, timestamp_outside_service_day, service_date_mismatch |
| `alerts` | LAMP alerts history | one alert version × informed entity | end_before_start, duplicate_row, missing ids |
| `weather_hourly` | Open-Meteo | one hour (UTC) | missing temperature, implausible values, duplicate_hour |
| `facilities` | MBTA V3 | one elevator/escalator | missing id/type, coordinates_out_of_range, duplicate_key |
| `gtfs_routes`, `gtfs_stops`, `gtfs_trips`, `gtfs_stop_times`, `gtfs_calendar`, `gtfs_calendar_dates` | GTFS static | one row per GTFS record | missing required fields, invalid types/times, duplicate_key |

Contracts for every table live in `pipelines/src/transitiq_pipelines/silver/contracts.py`; an upstream type change fails that partition as schema drift instead of silently breaking downstream models.

## Gold layer (Phase 4, dbt)

dbt (dbt-duckdb) builds the star schema from the silver views. Every gold model has an **enforced contract** (declared column types) and data tests.

```powershell
docker compose run --rm pipelines transitiq-silver publish   # silver Iceberg -> DuckDB views
docker compose run --rm pipelines dbt build                  # models + contracts + tests
docker compose run --rm pipelines dbt source freshness       # is silver up to date?
```

| Model | Grain |
|---|---|
| `dim_route`, `dim_stop`, `dim_date`, `dim_time_bucket`, `dim_weather_hour` | route, stop, date (with holidays and day type), 15-minute local bucket, weather hour |
| `fact_travel_time` | observed segment (previous stop -> stop) with scheduled time and delay |
| `fact_headway` | observed arrival with headway vs scheduled |
| `fact_bunching_event` | historical subway bunch (headway <= 25% of scheduled) |
| `fact_alert` | alert version |
| `fact_facility_outage` | elevator/escalator outage per facility |
| `mart_reliability_route_hour` | route x day type x 15-minute bucket: on-time rate, travel-time ratio p50/p90, headway CV and adherence, bunching index |
| `mart_stop_reliability` | stop x day type x 15-minute bucket: expected wait, headway p50/p90, reliability score |

Metric definitions: [D-015](docs/DECISIONS.md). Ghost trips and model predictions arrive in Phases 6 and 7.

## Daily pipeline (Phase 5, Airflow)

The `transitiq_daily` DAG (10:17 UTC) runs: 6 parallel ingests -> `silver_build` -> `silver_publish` -> `dbt_build` -> `quality_checks` -> `publish_gold`. Every step is an idempotent CLI command, so re-running a task or the whole DAG is safe. Open Airflow at http://localhost:8080 (local only, no login).

```powershell
docker compose up -d --build airflow                        # first time, or after dependency changes
# one time only, if ./data was created before Phase 5 (files were owned by root):
docker compose run --rm --user root pipelines chown -R 50000:0 /app/data /app/dbt
# one time only: prepare the warehouse volume (D-020) and rebuild silver into it from bronze
docker compose run --rm --user root pipelines chown 50000:0 /app/data/warehouse
docker compose run --rm pipelines transitiq-silver build --rebuild
docker compose run --rm pipelines transitiq-gold quality    # the checks on their own
docker compose run --rm pipelines transitiq-gold publish    # local Postgres (+ Neon if configured)
```

Quality checks (D-019): freshness, volume vs 28-day median, bronze/silver/gold reconciliation, quarantine rate, duplicates, null share, weather coverage. A failing check stops the run before publishing.

## Real-time: ghost trips and bus bunching (Phase 6)

```powershell
docker compose --profile realtime up -d realtime      # collect MBTA GTFS-Realtime every 30 s
docker compose --profile realtime stop realtime       # stop collecting
```

The collector writes compact snapshots to bronze (D-021). The daily DAG turns them into `silver.rt_*` tables and the gold models `fact_ghost_trip` (scheduled bus / commuter rail / ferry trips that never ran), `fact_bus_arrival` and bus events in `fact_bunching_event` (D-022). Ghost and bunching metrics exist only for periods the collector covered.

A trip is judged only if one unbroken collection window covers all of it, and bus headways are never measured across a gap (D-024). Keep the PC awake while collecting: if it sleeps, the collector logs `collection gap ... suspended` and those minutes are simply missing. First real numbers are in [METRICS.md](METRICS.md#real-time-phase-6).

```powershell
docker compose --profile realtime logs realtime | Select-String "gap|stats"   # why and when it paused
```

## Leave-By Planner models (Phase 7)

```powershell
docker compose run --rm pipelines transitiq-ml dataset    # simulated riders from gold (one file per month)
docker compose run --rm pipelines transitiq-ml train      # fit p50/p80/p90/p95, calibrate, test
docker compose run --rm pipelines transitiq-ml report     # print the current model's report
```

Each training row is a simulated rider who reaches station O at a random time on a real day and goes to station D. The target is the **measured** time until they arrive at D on the first real train that left O after them and reached D (wait plus ride, any branch). Features are what a planner can know at that moment: line, stations, scheduled ride time and headway, calendar, weather, active MBTA service alerts, and how the line ran in the previous hour (D-027).

One LightGBM model per quantile (50, 80, 90, 95%), trained on the oldest days. The newest 60 days are held out and never used to fit anything. A conformal shift fitted on the 30 days before them fixes the calibration. The **schedule-only baseline** is what the timetable promises: scheduled ride time plus a wait uniform over the scheduled headway. Calibration (how often real journeys fell under each estimate) and pinball loss against that baseline are in [METRICS.md](METRICS.md#leave-by-planner-models-phase-7). Runs are tracked in MLflow (sqlite store on the warehouse volume); `transitiq_weekly_ml` retrains every Sunday.

## API (Phase 8)

```powershell
docker compose run --rm pipelines transitiq-ml export     # package the current model for the API
docker compose up -d --build api                          # http://localhost:8000/docs
```

Interactive docs at http://localhost:8000/docs. Every `/v1` endpoint works without a key at a low per-IP rate (30 requests a minute); an `X-API-Key` header raises it. Create keys with `docker compose exec api python -m transitiq_api.cli create-key --name me`.

| Endpoint | What it answers |
|---|---|
| `GET /v1/planner/leave-by` | "Leave by 8:24 to arrive by 9:00 on 90% of days like this one", from the Phase 7 models, the schedule profile, the weather forecast and live alerts, with the timetable's answer for comparison |
| `GET /v1/planner/trip` | Any two subway stations, with up to 3 changes: each leg with its Green Line branches, platform times and spread (D-035) |
| `GET /v1/journeys` | Trip options between two MBTA stations or stops (ids from `/v1/places/*`), mixing bus, subway, Silver Line and Commuter Rail, best first; optional walking at either end; subway legs with the model's spread (D-037, D-038) |
| `GET /v1/journeys/best-time` | Time to allow for each arrival time in a window ("When is it best to go?") |
| `GET /v1/places/suggest` | Stations and stops matching what is typed, with the routes serving each (type-ahead) |
| `GET /v1/places/nearby`, `/v1/places/lookup` | The closest stations and stops to a point, with walking minutes (the point is used for that answer only); one place by id |
| `GET /v1/network/stations/{id}/routes` | Every route serving a station |
| `GET /v1/planner/trips` | Up to 3 route options, best first, for "arrive by" or "leave at / leave now" (D-036) |
| `GET /v1/planner/sweet-spot` | The same trip for every 15 minutes in a window: when it is quickest to travel |
| `GET /v1/planner/stations` | Stations the planner can answer for |
| `GET /v1/network/routes`, `/routes/{id}` | Every MBTA route (subway, Green branches, Silver Line, bus, Commuter Rail, ferry); track shapes and ordered stations |
| `GET /v1/live/status` | How each subway line is running now: normal, notice, delays, major |
| `GET /v1/live/accessibility` | Elevator, escalator and access alerts now, optionally for given stations |
| `GET /v1/routes`, `/v1/routes/{id}` | On-time rate, headway adherence, bunching and ghost rate, overall and by 15-minute bucket |
| `GET /v1/stations`, `/v1/stations/{id}` | Search; expected wait by time of day; elevator and escalator outages now |
| `GET /v1/ghost-trips/leaderboard`, `/summary` | Routes whose scheduled trips most often never ran |
| `GET /v1/bunching/leaderboard` | Routes with the most bunching events |
| `GET /v1/accessibility/outages` | Elevator and escalator outages, active or recent |
| `GET /v1/live/predictions`, `/vehicles`, `/alerts` | MBTA V3 data through a cache (20 / 10 / 60 s), so many riders cost one upstream call; vehicles for up to 12 routes in one call |
| `GET /v1/meta`, `/health` | Data freshness, model calibration, dependencies |

The API reads only the published gold tables (aggregates, no rider data) and the model export; it never touches the DuckDB warehouse (D-032). Latency is in [METRICS.md](METRICS.md#api-phase-8).

## Web app (Phase 9)

```powershell
docker compose up -d --build web          # http://localhost:3000 (needs the api service and an exported model)
```

Set `NEXTAUTH_SECRET` in `.env`, plus `DEMO_LOGIN_PASSWORD` (a local demo account) and/or `GITHUB_ID` / `GITHUB_SECRET` (a free GitHub OAuth app) to sign in, and `TRANSITIQ_API_KEY` (from `transitiq-api create-key`) so the web server gets the higher API limit.

| Page | What it shows |
|---|---|
| `/` | Where are you going? (planner), live status of every subway line, your next saved trip with a countdown |
| `/plan` | One planner, MBTA stop to MBTA stop: pick From and To from suggestions (any station or bus stop, with the routes serving it); From also offers the stops near you. Leave now, leave at or arrive by. **Advanced:** walk to the first station, walk after the last one, margin. Up to 5 options mixing buses, subway, Silver Line and Commuter Rail, step by step with a map, elevator warnings, "to be safe, leave by", live departures for the first ride, departures at the start, and "When is it best to go?" for arrive-by trips |
| `/buses`, `/buses/[id]` | Find a route by number or place; Silver Line and frequent routes; each route's map with live buses, alerts, and stops in order with the next buses |
| `/commutes` ("My trips") | Saved trips between any stations or stops (sign-in required), soonest first, each planned like the planner; Commute Guard settings (notifications on this device, email, weekly email, quiet hours, test) and a bell per trip; export as JSON (trips, settings, devices, notifications); delete all my data |
| `/map` | Track shapes in line colours, stations (tap for next arrivals), vehicles pointing their way; all subway, Green B/C/D/E, Silver Line, any Commuter Rail line or bus route; nearest station from your location |
| `/lines`, `/lines/[id]` | Report cards: a grade, the best and worst hours, hour-by-hour regularity and bunching, live alerts, stations |
| `/stations`, `/stations/[id]` | Search and A-Z list; a departure board (each line with both directions, then Silver Line, Commuter Rail and buses), every route serving the station, elevator status, typical wait by hour |
| `/accessibility` | Elevators and escalators out now (live MBTA alerts), longest-running outages |

**Install it as an app:** open the site in Chrome or Edge (desktop or Android) and choose *Install TransitIQ* (the prompt, or the install icon in the address bar); on iPhone use Safari's *Share, Add to Home Screen*. It opens full screen with a bottom tab bar; recently opened pages work offline (the service worker runs in production builds only).

The browser talks only to the Next.js server; the server calls the API with its key and keeps saved commutes in Postgres (`app` schema), never in the public API (D-034).

## Commute Guard (Phase 10)

About an hour before you would leave for a saved trip, the API checks it against live MBTA alerts, only on the part of each route you ride. If your bus or train is delayed, you get a push notification (and an email, if you chose) with a new leave-by time; if it is suspended, replaced by shuttles or your stop is closed, you get another way to go. Elevator outages at your stations are mentioned. On Sunday evenings you can get an email with your trips' leave-by times and any closures planned on your routes. Each notice is sent once per trip, day and set of alerts, outside your quiet hours (D-039).

Set it up once (all free; values go in `.env`, never in Git):

1. A shared secret: `python -c "import secrets; print(secrets.token_urlsafe(32))"` -> `TRANSITIQ_GUARD_TOKEN`.
2. Web Push keys: `docker compose run --rm api python -m transitiq_api.cli vapid-keys` -> `TRANSITIQ_VAPID_PUBLIC_KEY`, `TRANSITIQ_VAPID_PRIVATE_KEY`.
3. Gmail: turn on 2-Step Verification, create an app password (Google Account > Security > App passwords) -> `TRANSITIQ_SMTP_USER` (your Gmail address), `TRANSITIQ_SMTP_PASSWORD` (the 16 letters).
4. `docker compose up -d --build api web airflow`, then in Airflow (http://localhost:8080) unpause `transitiq_commute_guard` and `transitiq_weekly_digest`.
5. In the app, My trips > Commute Guard: turn on notifications on this device, add your email, Send me a test.

Push works in Chrome, Edge and Firefox on desktop and Android, and on iPhone only for the app added to the home screen; browsers allow it on `localhost` and on HTTPS sites (your phone, until Phase 12, needs the deployed HTTPS app). The internal endpoints (`/internal/guard/run`, `/weekly`, `/test`) are hidden and refused without the token; a dry run shows what would be sent:

```powershell
Invoke-RestMethod -Method Post -Headers @{ "X-Guard-Token" = $env:TRANSITIQ_GUARD_TOKEN } "http://localhost:8000/internal/guard/run?dry_run=true"
```

## Ask TransitIQ (Phase 11)

Ask a question in plain English on the **Ask** page ("Which Green Line branch bunches the most?", "What is the average wait at Park Street on weekday evenings?"). Gemini Flash-Lite writes one SQL query over the public reliability tables; TransitIQ checks it, runs it as a read-only database role, and shows a short answer with the table and the query, so you can check it. Live arrivals, fares and the future are out of scope, and it says so. Only your question is sent to Google, never your trips or account (D-040).

Set it up once (free; values go in `.env`, never in Git):

1. A Gemini API key from Google AI Studio (https://aistudio.google.com/apikey) -> `GEMINI_API_KEY`.
2. The read-only role, created by the role that publishes gold (run it after `docker compose up -d api`):
   `docker compose exec api python -m transitiq_api.cli ask-role` -> copy the printed `TRANSITIQ_ASK_DATABASE_URL=...` line into `.env`.
3. `docker compose up -d api web`, then open http://localhost:3000/ask. `GET http://localhost:8000/v1/ask/status` says whether Ask is on and why not.

Limits: 20 questions a day and 3 a minute per person, 150 a day for everyone (the free tier), repeated questions free from a cache. Evaluation (52 questions with reference SQL, including 14 held out while tuning): `docker compose exec api python -m transitiq_api.cli ask-eval --out /tmp/ask_eval.json`; results in [METRICS.md](METRICS.md).

## AWS ingestion design (on LocalStack)

EventBridge schedules trigger an **ingest** Lambda that writes raw files to the **bronze** bucket: live MBTA V3 alert snapshots every 30 minutes, the facility list daily, and a daily heartbeat. Each new bronze NDJSON file triggers a **validate** Lambda that writes valid rows (with lineage columns) to **silver** and rejected rows (with a reason) to **quarantine**. Failed async events go to an **SQS dead-letter queue**. Details and diagram: [infra/terraform/README.md](infra/terraform/README.md).

Needs [Terraform](https://developer.hashicorp.com/terraform/install) 1.9 or newer.

```powershell
docker compose up -d --wait localstack
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform apply
python scripts\e2e_localstack.py
```

## CI

GitHub Actions runs Ruff, pytest (including moto-mocked Lambda tests), `terraform fmt` and `terraform validate`, and a docker-compose validation. When the `LOCALSTACK_AUTH_TOKEN` repo secret is set, it also starts LocalStack, runs `terraform apply`, runs the end-to-end check, and destroys the stack.

## Docs

- [Decisions](docs/DECISIONS.md)
- [Data sources](docs/DATA_SOURCES.md)
- [Metrics](METRICS.md)

## Known limitations (so far)

- LocalStack's free Hobby plan does **not enforce IAM policies**. Least-privilege IAM is written in Terraform and the deployed policies are checked by code, but LocalStack does not prove AWS would deny a call. See D-002 and D-007.
- Silver is NDJSON until Phase 3 switches it to Parquet + Iceberg (D-006).
- LocalStack's free plan has no persistence, so its bronze bucket is wiped on restart. Durable history lives in `data/bronze/` on the laptop (D-009).
- `transitiq-silver` must run in Docker on Windows (PyIceberg path bug, D-012).
- The DuckDB warehouse file allows one writer at a time: don't run `docker compose run pipelines ...` commands while the Airflow DAG is running.
- Only compact gold tables are published to Postgres; detailed facts stay in DuckDB (D-018).
- Ghost trips are judged only for commuter rail, bus and ferry (subway real-time trip ids do not match the schedule), and only while the local collector was running (D-021, D-022).
- No public per-day bus history was found; bus reliability will come from our own GTFS-Realtime sampling (Phase 6).
- Airflow runs in single-container `standalone` mode with login disabled. Local development only.
- The API's rate limits live in memory, so they are per process; fine for one free-tier instance, not for several (D-032).
- Trips are timed by the MBTA schedule; only subway legs carry a reliability estimate, because only the subway has public history (D-037). Walking between stops uses straight-line distance x 1.25, not a street map.
- Trips start and end at MBTA stations or stops, not street addresses (D-038); walking to and from them is a setting, not a street route.
- Building the compact timetable peaks near 900 MB of memory; fine in Docker on the laptop, too much for a 512 MB free host (to solve in Phase 12).
- Sign-in is GitHub OAuth or a demo account; there is no email/password sign-up (D-034).
- Commute Guard runs while the laptop and Airflow are on; until deployment (Phase 12) it misses trips when they are off. Bus and Commuter Rail disruptions come from MBTA alerts only (there is no model for them); delays without an alert are not caught (D-039).
- Ask TransitIQ answered 41 of 45 data questions correctly in our evaluation (all 12 held-out ones); it can still misread a question, which is why the rows and SQL are always shown. It knows only the published gold tables, not live data, and depends on Gemini's free tier (D-040).
- The models cover the subway only (LAMP history). Bus, commuter rail and ferry have no public per-day history (D-027).
- Training uses observed weather; the planner will use a forecast, which is less accurate. Recent delay is known only for "leave now" plans; for a future date it is set to typical (D-027).

## Credits

Transit data provided by the Massachusetts Department of Transportation (MassDOT) and the MBTA, under the MassDOT Developers License Agreement. TransitIQ is not affiliated with or endorsed by MassDOT or the MBTA. Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
