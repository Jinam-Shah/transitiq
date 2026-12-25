# Decisions

Each entry: problem, options, choice, reason, cost impact.

---

## D-001: Monorepo layout (2026-11-04)

- **Problem:** The project spans infrastructure, pipelines, dbt, ML, an API, and a web app.
- **Options:** (a) one repo per part, (b) a single monorepo.
- **Choice:** A monorepo with `infra/`, `pipelines/`, `dbt/`, `ml/`, `api/`, `web/`, `docs/`.
- **Reason:** One CI pipeline, one place for docs and metrics, and contract tests can read schemas across parts (for example, Parquet schemas vs dbt sources).
- **Cost impact:** None. GitHub Actions is free for public repos.

## D-002: LocalStack now needs a free auth token (2026-11-04)

- **Problem:** The spec says "LocalStack Community." Since LocalStack's 2026.03.0 release there is a single image that refuses to start without an auth token. The temporary bypass ended on April 6, 2026.
- **Options:** (a) LocalStack free **Hobby** plan with an auth token, (b) pin an old pre-token image, (c) moto server only, (d) a community fork.
- **Choice:** (a) LocalStack Hobby plan, image `localstack/localstack:2026.3.0`, with the token in `.env` locally and in the `LOCALSTACK_AUTH_TOKEN` GitHub secret for CI. Lambda unit tests will still use **moto** (no token needed).
- **Reason:** Hobby is free, needs no credit card, and includes S3, Lambda, EventBridge, SQS, and IAM, plus CI use under a fair-use policy (checked on localstack.cloud/pricing on 2026-11-04). Old pinned images get no fixes, and forks are new and unproven.
- **Limits to be honest about:**
  - Hobby is for **non-commercial** use only. This is a personal portfolio project, so it fits.
  - **IAM policy enforcement is not included in Hobby.** LocalStack will accept the least-privilege IAM policies we write in Phase 1 but will **not enforce** them. We will validate policies another way (static checks in Phase 1), and the README will say so.
  - If the token is missing in CI (for example, on a fork), the stack smoke job skips itself instead of failing.
- **Cost impact:** $0.

## D-003: Airflow 3 in `standalone` mode for local development (2026-11-04)

- **Problem:** Airflow's official compose file runs 6+ containers, which is heavy on a laptop.
- **Options:** (a) the full official compose file (Celery, Redis, workers), (b) `airflow standalone` with LocalExecutor and Postgres.
- **Choice:** (b), image `apache/airflow:3.1.0-python3.12`, sharing the project's Postgres container (separate `airflow` database).
- **Reason:** One container, enough for daily batch DAGs. Login is disabled locally (`SIMPLE_AUTH_MANAGER_ALL_ADMINS`) because it binds only to the developer's machine. Not a production setup, and the README says so.
- **Cost impact:** $0, lower RAM use.

## D-004: Postgres host port 5433 (2026-11-04)

- **Problem:** Many Windows machines already have Postgres on 5432.
- **Choice:** Map the container to host port `5433` by default (configurable in `.env`).
- **Cost impact:** None.

## D-005: Local Terraform state (2026-11-06)

- **Problem:** Terraform needs somewhere to store state.
- **Options:** (a) local state file, (b) S3 backend with locking (in LocalStack or real AWS), (c) Terraform Cloud free tier.
- **Choice:** (a) local state, gitignored.
- **Reason:** The stack only ever targets a throwaway emulator, and CI creates and destroys it in the same job. A remote backend adds setup without adding safety here. On real AWS the right choice is (b).
- **Cost impact:** $0.

## D-006: Event-driven validation with Lambda code limited to stdlib + boto3 (2026-11-06)

- **Problem:** How bronze files reach validation, and how to package the Lambdas.
- **Options:** (a) S3 ObjectCreated → validate Lambda directly, (b) S3 → SQS → Lambda, (c) a scheduled batch job. For packaging: (i) plain zip with stdlib + boto3, (ii) zip plus a dependency layer (e.g. pyarrow), (iii) container images.
- **Choice:** (a) and (i).
- **Reason:** Direct S3 triggers are the simplest pattern that still gives retries plus a dead-letter queue (async invoke config + DLQ). Volume is small (a few files per hour), so SQS buffering isn't needed yet. Keeping to stdlib + boto3 (already in the Lambda runtime) means no build step on Windows. **Silver is NDJSON in Phase 1**; Phase 3 switches it to Parquet + Iceberg and will revisit packaging, because pyarrow is too large for a plain zip.
- **Cost impact:** On real AWS this design would sit in the Lambda, S3 and SQS free tiers at this volume. $0 here on LocalStack.

## D-007: Verify least-privilege IAM statically (2026-11-06)

- **Problem:** LocalStack's Hobby plan accepts IAM policies but does not enforce them (D-002), so "the Lambda worked" proves nothing about permissions.
- **Options:** (a) trust the Terraform code, (b) a paid LocalStack plan with IAM enforcement, (c) read the deployed policies back and check them with code.
- **Choice:** (c). `scripts/iam_check.py` fails on wildcard actions, `*` resources, NotAction/NotResource, attached managed policies, and role-specific forbidden actions (e.g. the ingest role must not read bronze). The e2e script runs it against what LocalStack actually stored; unit tests cover the checker itself.
- **Reason:** Free, automatic in CI, and catches the most common least-privilege mistakes. It does **not** prove AWS would deny a call, and the README says so.
- **Cost impact:** $0.

## D-008: Terraform and AWS provider versions (2026-11-06)

- **Choice:** Terraform 1.17.1 in CI (`>= 1.9` allowed locally), AWS provider `~> 6.0` (lock file pins 6.72.0), archive provider `~> 2.7` (2.8.1). The lock file includes Windows, Linux and macOS hashes so `terraform init` behaves the same on every machine.
- **Reason:** Current stable releases at the time of writing; the lock file makes builds reproducible.

## D-009: Durable bronze on local disk; LocalStack S3 for the Lambda path (2026-11-06)

- **Problem:** Phase 2 must hold months of history in bronze. LocalStack keeps state only in memory unless persistence is enabled, and persistence is listed only for the paid Base and Ultimate plans (docs.localstack.cloud, checked 2026-11-06). A restart would wipe a year of backfill.
- **Options:** (a) bronze only in LocalStack S3, re-downloading after every restart; (b) MinIO (a free S3-compatible server) in docker-compose; (c) a local folder with the same key layout as S3, plus the S3 store for the Lambda path.
- **Choice:** (c). One `BronzeStore` interface with two implementations: `LocalBronzeStore` (`data/bronze/`, durable) and `S3BronzeStore` (LocalStack bucket). The backfill CLI defaults to local; `--store s3` writes to LocalStack. The scheduled Lambda writes live V3 snapshots to S3 to demonstrate the AWS design.
- **Reason:** No new service to run, no repeated multi-hundred-MB downloads, and DuckDB/PyIceberg read local Parquet directly in Phase 3. Keys are identical in both stores, so moving to real S3 is a configuration change. MinIO would add a second S3 emulator next to LocalStack and confuse the "where it runs" story.
- **Honest limit:** The data in LocalStack's bucket is a demo of the design, not the system of record. The README says so.
- **Cost impact:** $0. Roughly 0.7 GB of disk for a year of history (to be measured and recorded in METRICS.md).

## D-010: One pipelines package for the CLI and the Lambdas (2026-11-06)

- **Problem:** The same fetch-and-store logic is needed locally (backfill) and in Lambda (scheduled snapshots). Copying code into each Lambda folder would drift.
- **Choice:** An installable package, `transitiq_pipelines` (`pipelines/src`), with a stdlib-only core (HTTP with retries, storage, checkpoints). Terraform zips the package once and both Lambdas use different handlers. Heavy libraries (pyarrow) are imported lazily, only by local backfills; a test-style check confirms the Lambda modules import without pyarrow.
- **Reason:** One implementation, unit-tested once. Stdlib + boto3 keeps the Lambda zip small (no layer) and avoids Windows build steps.
- **Cost impact:** $0.

## D-011: Bronze immutability and idempotent re-runs (2026-11-06)

- **Problem:** Re-running a backfill must never create duplicates, and bronze must never be overwritten, yet upstream files (LAMP days, the alerts file, GTFS) are republished in place.
- **Choice:**
  - Every key includes the **upstream version** (LAMP `last_modified`, GTFS `ETag`, or our fetch timestamp for API snapshots), so a republished file becomes a **new** key and older versions are kept.
  - Writes refuse existing keys: local writes check first and rename atomically; S3 writes use a conditional put (`IfNoneMatch="*"`), which also means the ingest role needs no read permission.
  - Per-source **checkpoints** (`data/checkpoints/<source>.json`) record what was fetched and at which version; re-runs skip finished partitions, and failed partitions are retried on the next run.
  - Weather months are only marked complete once they ended at least 7 days ago (archive lag); before that they are stored as dated `_partial_` files.
- **Reason:** Replays are cheap and safe, and silver (Phase 3) can always pick the newest version per partition while bronze keeps the full history of what upstream published.
- **Cost impact:** Slightly more disk when upstream republishes. LAMP republished all historical days on 2026-10-22, so expect occasional full re-downloads of the range you keep.

## D-012: Run silver (Iceberg) jobs in a Linux Docker container (2026-11-09)

- **Problem:** PyIceberg cannot handle Windows drive-letter paths: `urlparse` reads `C:` as a URI scheme, so local file IO fails ([apache/iceberg-python#3720](https://github.com/apache/iceberg-python/issues/3720), open when checked on 2026-11-09). The development laptop runs Windows.
- **Options:** (a) patch PyIceberg path handling ourselves, (b) WSL, (c) a small `pipelines` Docker image (python:3.12-slim) run with `docker compose run`, (d) store the warehouse in LocalStack S3 (lost on restart, D-009).
- **Choice:** (c). `docker compose run --rm pipelines transitiq-silver build`. The repo is mounted into the container, so code edits apply without rebuilding. The CLI refuses to run on Windows with a message showing the Docker command. Iceberg tests are skipped on Windows and run in CI and in the container.
- **Reason:** Matches the spec ("Iceberg, dbt, training run in local Docker"), is identical locally and in CI, and avoids carrying a patch to a third-party library. dbt (Phase 4) and training (Phase 7) will reuse the same image.
- **Cost impact:** $0. About 1 GB of disk for the image.

## D-013: Silver design: DuckDB rules, Iceberg tables, quarantine files (2026-11-09)

- **Problem:** Turn raw bronze into typed, validated, deduplicated tables that can always be rebuilt from bronze, with rejected rows kept and counted.
- **Choice:**
  - **Contracts in code** (`silver/contracts.py`): one Arrow schema per silver table (the source of truth) and a bronze contract per upstream file. Bronze type changes (e.g. an integer column arriving as text) fail that partition as `schema drift` and keep the previous good data.
  - **Rules as SQL** run by DuckDB: each table's query returns the contract columns plus `_reason`, which is NULL for valid rows. One shared engine splits valid and rejected rows and adds lineage (`_source_file`, `_source_sha256`, `_loaded_at`).
  - **Iceberg via PyIceberg** with a SQLite catalog in `data/warehouse/`. `subway_events` is partitioned by `service_date` and loaded one month per commit, overwriting exactly the days being loaded. Other tables are replaced whole when their input changes.
  - **Quarantine** as Parquet in `data/quarantine/<table>/<partition>.parquet` with `_reason` and `_row_number`, so every rejected row can be traced to its bronze file and line.
  - **Checkpoints** per table record the bronze version and counts per partition; re-runs skip unchanged inputs; `--force` replays; `--rebuild` drops and recreates after a deliberate contract change.
- **Things real data taught us (fixed and covered by tests):** DuckDB auto-detects `name=value` folders as Hive partitions and silently replaced LAMP's integer `service_date` with the folder's text value, so all reads set `hive_partitioning = false`. DuckDB's CSV sniffer mis-read a quoted GTFS headsign containing commas, so the CSV dialect is explicit. About 22% of LAMP alert rows legitimately have no active-period start, so that is not a rejection rule. On the full alerts file inside Docker, DuckDB intermittently raised an INTERNAL integer-cast error tied to a `hash()` (UBIGINT) dedupe column; duplicates are now found by partitioning on the raw key columns instead (same results, same speed).
- **Cost impact:** $0. Everything runs locally.

## D-014: dbt reads silver through DuckDB views over the current Iceberg files (2026-11-09)

- **Problem:** dbt-duckdb must read the Iceberg tables written by PyIceberg into a SQLite catalog.
- **Options:** (a) DuckDB's `iceberg` extension (downloaded at runtime; reads a metadata file path, not a SQLite catalog), (b) dbt-duckdb's PyIceberg plugin (loads whole tables into memory; `subway_events` is 14.5M rows), (c) ask PyIceberg for the current snapshot's data files and create `silver.<table>` views over exactly those Parquet files.
- **Choice:** (c), as `transitiq-silver publish`. It refuses to publish a table that has delete files, because our writes are copy-on-write and a view over data files alone would then be wrong. Missing tables become empty, typed views, so dbt always compiles.
- **Reason:** No runtime downloads, streaming reads by DuckDB, and correctness is checked rather than assumed.
- **Cost impact:** $0.

## D-015: Metric definitions used in the gold layer (2026-11-09)

These are TransitIQ's definitions, not official MBTA metrics; all thresholds are dbt `vars` in `dbt/dbt_project.yml`.
- **Segment:** previous stop to this stop on the same trip. LAMP's `travel_time_seconds` equals arrival at this stop minus departure from the previous one (checked on real trips).
- **On time (segment):** actual travel <= scheduled + 60 s.
- **Headway regularity:** coefficient of variation (stddev / mean) of observed headways. **Headway adherence / stop reliability score:** share of headways <= 150% of scheduled.
- **Bunching (historical subway):** a train arriving within 25% of the scheduled headway of the train before it at the same stop; `after_long_gap` marks bunches preceded by a headway >= 150% of scheduled. Bus bunching follows from real-time sampling in Phase 6.
- **Expected wait:** for a rider arriving at a random time, E[h^2] / (2 E[h]), which grows with irregular headways even when the average headway is unchanged.
- **Peak periods:** 07:00-09:00 and 16:00-18:30 local time.
- **Day type:** weekday, saturday, sunday, holiday (US federal holidays plus Patriots' Day, generated from the rules by `scripts/make_holidays.py`).
- **Facility outage:** an elevator/escalator closure alert per facility; starts at the first active period (or creation), ends at closure or the last active end; open outages have a null end.
- **Keys:** natural keys from the sources (route_id, stop_id, date, bucket). Surrogate keys would add joins without benefit at this scale.

## D-016: dbt in the Docker image; public docs built from synthetic data (2026-11-09)

- **Choice:** dbt-core 1.11.16 + dbt-duckdb 1.11.0 are installed only in the `pipelines` image (`requirements-dbt.txt`). Gold models are DuckDB tables in `data/warehouse/transitiq.duckdb`, schema `gold`, with **enforced dbt contracts** (every column's type is declared, and dbt fails if the SQL produces anything else). The CI job builds a small, internally consistent synthetic warehouse (`transitiq-silver sample`), runs `dbt build` on it, and publishes `dbt docs generate --static` to GitHub Pages.
- **Reason:** dbt pulls many compiled packages and Windows Smart App Control has already blocked one compiled dependency, so Docker keeps local and CI identical. Real data never goes into Git or CI; the docs describe the schema, lineage and tests, and their row counts come from the synthetic sample (stated on the docs link in the README).
- **Cost impact:** $0. GitHub Pages is free for public repositories.

## D-017: Airflow runs pipeline steps in an isolated virtualenv (2026-11-09)

- **Problem:** Airflow tasks need our package plus dbt, PyIceberg, DuckDB and psycopg. Installing those into Airflow's own Python risks dependency conflicts with Airflow's pinned constraints.
- **Options:** (a) pip-install everything into the Airflow image, (b) DockerOperator launching the `pipelines` image (needs the Docker socket and host-path mounts, fragile on Windows), (c) a custom Airflow image with a separate virtualenv `/opt/transitiq-venv` and BashOperator tasks that call it.
- **Choice:** (c). `airflow/Dockerfile` extends `apache/airflow:3.1.0-python3.12` with the virtualenv (`pipelines/requirements-runtime.txt`, pins checked against `pyproject.toml` by a test). The repo is mounted at `/app` and put on `PYTHONPATH` for task commands, so code changes need no rebuild. It must be `/app` in **every** container: the Iceberg SQLite catalog stores absolute metadata paths, and the first Airflow run failed in `silver_build` because the tables had been created under `/app` by the `pipelines` container while Airflow mounted the repo elsewhere. A test now asserts both services use the same mount. They must also run as the **same user** (`AIRFLOW_UID`, default 50000): the second attempt failed with `PermissionError` because the `pipelines` container had created the warehouse folders as root. Existing data needs a one-time `chown` (see README).
- **Testability:** the DAG's steps live in `transitiq_pipelines/orchestration.py` (stdlib only). Unit tests check the dependency order and that every command parses with the real CLI parsers. CI builds the Airflow image and imports the DAGs with `DagBag`.
- **Cost impact:** $0. About 1 GB more image.

## D-018: Publish only compact gold tables to Postgres / Neon, atomically (2026-11-09)

- **Problem:** The app needs gold data in PostgreSQL (Neon free tier: 1 GB storage per project, 100 CU-hours and 5 GB transfer per month, no card; checked on neon.com/pricing 2026-11-09). The full facts (13.7M segments, 13.6M headways) would not fit.
- **Choice:** `transitiq-gold publish` copies a fixed list of tables: all dimensions, both reliability marts, facility outages, the last 180 days of alerts, the last 90 days of bunching events, and 30 days of quality results. Detailed facts stay in DuckDB. Each table is created as `gold.<t>__new`, filled with `COPY`, then swapped in with `DROP` + `RENAME` + primary key inside one transaction, so readers never see a partial table and re-runs are idempotent. Every table has a row limit checked before writing; the database size is checked after against an 800 MB budget. `--target auto` always publishes to the local Docker Postgres and also to Neon when `NEON_DATABASE_URL` is set.
- **Reason:** Free-tier safety with headroom, and the app reads small, indexed tables.
- **Cost impact:** $0.

## D-019: Cross-layer quality checks after dbt (2026-11-09)

- **Problem:** dbt tests validate each model, but not whether today's load is complete or whether layers agree.
- **Choice:** `transitiq-gold quality` runs 8 checks with pass / warn / fail thresholds: freshness of the newest subway day, volume of the newest day versus the 28-day median, bronze-row = silver-row reconciliation per day, silver-to-gold ratio, quarantine rate, duplicate segments, share of segments without a scheduled time, and weather coverage. Results go to `ops.quality_results` (published to Postgres) and `data/quality/*.json`. Any fail stops the DAG before publishing.
- **Cost impact:** $0.

## D-020: Warehouse on a Docker volume, not the Windows-shared folder (2026-11-09)

- **Problem:** The first full Airflow run failed in `dbt_build` with operating-system IO errors: DuckDB could not read a silver Parquet file written seconds earlier, and could not commit to `transitiq.duckdb`. The same models passed 76/76 in Phase 4. The warehouse lived in `C:\Projects\transitiq\data`, which Docker Desktop shares into Linux containers; heavy database IO across that boundary is slow, and Windows real-time scanning touches freshly written files (the same class of problem as the Phase 2 `WinError 5`).
- **Options:** (a) retry and hope, (b) a Windows Defender exclusion for the folder (changes the laptop's security settings), (c) put the warehouse on a named Docker volume that both containers mount.
- **Choice:** (c). `data/warehouse` (Iceberg tables, SQLite catalog, DuckDB file) is the `warehouse` volume, mounted at `/app/data/warehouse` in `airflow` and `pipelines`. Bronze, checkpoints, run logs and quarantine stay in the shared folder (small, sequential writes). The volume is filled by **rebuilding silver from bronze** (`transitiq-silver build --rebuild`), not by copying, which also proves that silver is reproducible from bronze. DuckDB also gets a memory cap (`TRANSITIQ_DUCKDB_MEMORY`, default 4GB) and `dbt_build` retries once.
- **Trade-off:** the warehouse is no longer visible in Windows Explorer; inspect it through the containers.
- **Cost impact:** $0.

## D-021: GTFS-Realtime collector stores compact rows, plus periodic raw snapshots (2026-11-09)

- **Problem:** Ghost trips and bus bunching need continuous real-time observations. MBTA's TripUpdates feed was 819 KB per snapshot (27,237 stop predictions) and VehiclePositions 69 KB when checked on 2026-11-09; raw snapshots every 30 s would be about 2.5 GB per day.
- **Choice:** `transitiq-realtime collect` (a `realtime` Docker service) parses each snapshot into compact rows: every vehicle, and one row per trip with only its **next** stop prediction. Rows are buffered and written to bronze every 10 minutes as Parquet (one file per feed and UTC day). A raw gzip snapshot is also kept every 15 minutes, so the parser can be re-run on real data and replayed (`transitiq-realtime replay`). Snapshots whose feed header timestamp has not changed are skipped.
- **Measured:** 2.5 minutes of real snapshots = 10,258 rows, 172 KB, so about 100 MB per day at a 30 s interval (an estimate from that sample; to be measured on a real day in METRICS.md).
- **Honest limit:** the collector runs only while the laptop and Docker are on. Ghost-trip and bunching metrics exist only for covered periods, and every judged trip must lie fully inside a covered window (D-022). The scheduled GitHub Actions sampler from the hosting plan is built with the other schedules in Phase 10.
- **Cost impact:** $0. Disk on the laptop.

## D-022: Ghost-trip and live bunching definitions (2026-11-09)

- **Scope:** ghost trips are judged for **commuter rail, bus and ferry** only. Checked on a live snapshot: every scheduled bus and commuter-rail trip in the feed matched a GTFS trip id; the unmatched ones were all `ADDED` trips (extra service). Subway and light rail mostly use `ADDED` trip ids, so they cannot be matched to the schedule; subway reliability comes from LAMP history instead.
- **Coverage:** collector windows break at gaps over 5 minutes. A scheduled trip is judged only if a window covers it from 2 minutes before its scheduled start to 2 minutes after its scheduled end.
- **Status:** `canceled` if TripUpdates marked it CANCELED (riders were told); `ghost` if no vehicle was ever seen on it (`was_predicted` shows whether riders saw predictions for it anyway, which is the case the spec calls a ghost); `ran` if it reached at least 80% of its stops or was seen within 10 minutes of its scheduled end; otherwise `partial` (vanished partway).
- **Bus arrivals:** the last prediction made while a stop was still the trip's next stop, kept only once the trip moved on to a later stop, only if the prediction was at most 15 minutes from the snapshot, and **only for trips seen with a vehicle**. Without that last rule a ghost trip's advancing predictions created phantom arrivals and fake bunches; the synthetic sample caught this before it reached real data.
- **Bunching (bus):** same rule as subway (D-015), using the scheduled headway between this trip and the previous scheduled trip at the same stop, route and direction.
- **Verified:** a synthetic sample with known answers (six bus trips: ran, late, bunched, ghost, canceled, partial) is checked in CI by `scripts/check_sample_gold.py`.
- **Cost impact:** $0.

## D-023: Volume check compares the same weekday (2026-11-09)

- **Problem:** The first green Airflow run warned that 2026-11-08 had 0.51x the median volume. 2026-11-08 was a Sunday, and Sundays run far fewer trains than the weekdays it was compared with.
- **Choice:** compare the newest day with the median of the same weekday over the previous 4 weeks (falls back to all recent days when there are fewer than 2).

## D-024: Bus headways stay inside one collection window; collector logs why it paused (2026-11-09)

- **Problem:** The first real collection had three gaps of 19 to 64 minutes. Coverage windows already kept ghost-trip judgments honest, but bus headways were computed across gaps: the first bus seen after a 50-minute gap got a 50-minute "headway", and the next bunch was flagged as coming "after a long gap". That long gap was our outage, not the MBTA's. The collector also could not say why it paused: its stats showed no errors and no stale snapshots.
- **Choice:** `fact_bus_arrival` records the coverage window each prediction came from (`coverage_window_start`, matched with 1 minute of slack because TripUpdates timestamps can sit a few seconds outside the VehiclePositions windows). Bus headways and `gap_before_seconds` are partitioned by that window, so the first bus after a gap has no headway. The collector compares the wall clock with Linux's monotonic clock each loop: a jump in only the wall clock means the PC slept or Docker paused its VM ("suspended"); a long loop on both clocks means slow fetches ("slow"). Both are logged and counted in the stats line, and fetches time out after 20 s instead of 60 s.
- **Verified:** real recorded snapshots with a 6-minute hole cut in: 41 headways of up to 685 s would have spanned the gap, now none do. The synthetic sample's answers are unchanged.
- **Cost impact:** $0.

## D-025: dbt runs one model at a time, with a DuckDB memory cap set per machine (2026-11-10)

- **Problem:** After the real-time models were added, `dbt_build` in Airflow failed repeatedly. The audit log showed `state mismatch` (Airflow's worker process for the task died while dbt was still running), and the retry then hit `Could not set lock on file transitiq.duckdb`, because the old dbt still held the file. Docker Desktop had 7.27 GiB in total, about 5.5 GiB already used by other containers, while DuckDB was allowed 4 GB. With the cap lowered to 2 GB, DuckDB failed cleanly instead: `Out of Memory Error: could not allocate block of size 256.0 KiB (1.8 GiB/1.8 GiB used)` in `fact_alert`, with 4 models erroring and 48 skipped. dbt ran 4 models at once, and they all share one DuckDB memory cap.
- **Choice:** dbt threads default to 1 (`TRANSITIQ_DBT_THREADS`), so each model gets the whole cap; DuckDB's CPU threads per query are set by `TRANSITIQ_DUCKDB_THREADS` (default 4), because each thread needs its own buffers. The memory cap stays `TRANSITIQ_DUCKDB_MEMORY` (default 4GB; 2GB in `.env.example` for a laptop that also runs other projects). All three are read from `.env`.
- **Trade-off:** a slower build on large machines, which can raise the thread count in `.env`.
- **Cost impact:** $0.


## D-026: fact_alert built from small pieces; zero bus headways allowed, same-vehicle repeats removed (2026-11-12)

- **Problem 1:** With models running one at a time and a 2 GB cap (D-025), `fact_alert` still failed: `Out of Memory Error ... (1.8 GiB/1.8 GiB used)`. Reproduced on the real alert history (5,171,906 rows, 984,017 alert versions): the old query, one `GROUP BY` with `string_agg(DISTINCT ... ORDER BY ...)` per version, passed at 1, 1.5, 3 and 4 GB but **failed at 2 and 2.5 GB** with 4 DuckDB threads. DuckDB plans the aggregation differently at different caps, and 2 GB was a bad spot.
- **Choice 1:** build the scalar columns, the text columns (`DISTINCT ON`), and the route / stop / facility lists (distinct pairs first, then `list` + `list_sort`) as separate pieces and join them. Passes at every cap from 1 GB to 4 GB with 4 or 16 threads, about 7x faster (14.7 s to 2.1 s), and gives identical output (984,017 rows, 0 differences in any column).
- **Problem 2:** the dbt test `positive` on `fact_bunching_event.headway_seconds` failed with 38 rows of headway 0: two bus arrivals at the same stop, route and direction with the same timestamp.
- **Choice 2:** an arrival repeated by the **same vehicle** at the same stop within 2 minutes (for example under two trip ids around a terminal) is kept once in `fact_bus_arrival`. A headway of 0 between **different** vehicles is a real "two buses at once" bunch, so the test now allows 0 (`between 0 and 86400`). Subway headways come from LAMP and are unchanged.
- **Cost impact:** $0.

## D-027: Leave-By Planner models: simulated riders, LightGBM quantiles, conformal calibration (2026-11-12)

- **Problem:** "Leave by 8:12 to arrive by 9:00 on 90% of days like this" needs the distribution of door-to-platform-to-destination time: waiting **plus** riding, on the trains that actually ran. Segment travel times alone ignore waiting, and summing segment quantiles is not a quantile of the sum.
- **Target (what is learned):** a simulated rider reaches station O at a random moment (0 to 20 minutes before a real departure, so riders appear when trains run) on a real service day and goes to station D, a later stop of that train. The label is the measured time until they arrive at D on the **first train that left O at or after them and really reached D** (found with a DuckDB `ASOF JOIN`; any branch of the line counts, e.g. any Green Line branch from Park Street to Kenmore). 300 riders per line, direction and day. Rides that are negative or longer than 4x schedule + 30 min are flagged and dropped (a vehicle taken out of service that kept its trip id): 0.015% of rows in the development run. Ties (two records leaving a station in the same second) are broken deterministically, so the same gold data always gives the same rows.
- **Features (known at time t, nothing measured after t):** line, origin, destination, direction, segments, scheduled ride time and scheduled headway (branch headway when one branch serves the pair), local hour, day of week, day type and holiday, weather of that hour, active MBTA **service** alerts on the line (delays counted separately from shuttles, suspensions, closures and service changes; elevator, escalator, parking and bike alerts are excluded, because they were about half of all subway alerts and are always active), and how the line ran in the hour before t (actual / scheduled ride time, headway ratio, segment count). Walking time is added by the planner from the user's setting; transfers between lines are combined in Phase 8.
- **Model:** one LightGBM model per quantile (0.5, 0.8, 0.9, 0.95) on log(journey seconds) (a quantile of the log is the log of the quantile; errors become relative). Predictions are sorted so quantiles never cross.
- **Evaluation (spec D2):** split by service day: train, then 14 days for early stopping, then 30 days for calibration, then the **newest 60 days as the test set**, never used to fit or tune anything. A one-sided split-conformal shift per quantile, fitted on the calibration days, corrects coverage for drift since the training days. Reported: share of real journeys at or under each estimate, and pinball loss against the **schedule-only baseline**: scheduled ride time plus a wait uniform over the scheduled headway (the timetable taken at its word, rider arriving at a random time), so its q-quantile is ride + q x headway.
- **Options considered:** per-segment models summed (wrong for quantiles, ignores waiting); an empirical quantile table per pair and hour (no weather, alerts or recent delay, and sparse for rare pairs); a full door-to-door trip simulation over all station pairs (hundreds of millions of rows a year).
- **Honest limits:** subway only (the LAMP history); bus, commuter rail and ferry have no public per-day history. Training uses **observed** weather where the planner will use a forecast. Recent-delay features exist for "leave now"; for a future date the planner uses typical values. The scheduled ride time and headway come from the train the rider actually took (they are planned values, but which train came first is decided by operations).
- **Tracking:** MLflow with a sqlite store on the warehouse volume (`mlflow-skinny` + `alembic`; the file store is in maintenance mode in MLflow 3). Each run logs parameters, split dates, every test metric, and the model files. `transitiq_weekly_ml` (Airflow) rebuilds the newest month of rows and retrains on Sundays.
- **Where it runs:** the `pipelines` and Airflow containers on the laptop. LightGBM needs the OpenMP runtime (`libgomp1`), added to both images. Not on Windows directly: the warehouse is on the Docker volume, and the ML tests skip there.
- **Cost impact:** $0.

## D-028: Ghost trips are judged only on routes that report positions that day (2026-11-13)

- **Problem:** The first full real-time report gave a bus ghost rate of 5.71%. 393 of the 416 bus ghosts (95%) were on three rail-replacement shuttle routes (`Shuttle-BackBayClevelandCircle`, `Shuttle-BabcockStreetBackBay`, `Shuttle-FoxboroWalpole`): every one of their scheduled trips was a "ghost". These shuttles are in the GTFS schedule, but their buses do not report positions in GTFS-Realtime, so "never seen" says nothing about whether they ran.
- **Options:** (a) exclude routes named `Shuttle-*` (works today, breaks silently if MBTA renames them or another untracked service appears); (b) judge a route only on days when at least one of its trips was seen with a vehicle.
- **Choice:** (b). `fact_ghost_trip` joins scheduled trips to the routes that had a tracked, scheduled trip that service day. The synthetic sample now has a shuttle route with 3 scheduled trips a day and no positions; CI checks that none of its trips are judged.
- **Trade-off:** a route whose entire service vanished for a whole day (no vehicle at all) is not counted as ghosts; that case is visible as an outage, not as individual ghost trips. Excluding the three shuttles from the existing numbers gives 23 ghosts in 6,891 judged bus trips (0.33%).
- **Cost impact:** $0.


## D-029: Silver caps DuckDB memory and streams the alerts file into Iceberg (2026-12-03)

- **Problem:** After three weeks without runs, `silver_build` was killed by the kernel (exit code -9, out of memory). The weekly MBTA alerts file had changed, so all its rows were rebuilt at once. Measured on the real 5,171,976-row file: **6.3 GB peak** (an uncapped in-memory DuckDB stage, the full Arrow result, a cast copy, and PyIceberg's write buffers), in a Docker Desktop VM of 7.27 GB shared with Airflow, Postgres and other projects.
- **Choice:** every silver DuckDB connection gets the same memory cap as dbt (`TRANSITIQ_DUCKDB_MEMORY`, default 2GB), threads (`TRANSITIQ_DUCKDB_THREADS`) and a spill directory, so it writes to disk instead of growing. The alerts table is written through `split_stream`: valid rows leave DuckDB in 250,000-row batches and go into Iceberg in **one transaction** (first batch overwrites, the rest append), so only one batch is in Python memory and readers see either the old table or the complete new one.
- **Measured:** 5,171,976 rows: 2.7 GB peak with a 2GB cap, 1.8 GB with 1GB (was 6.3 GB), same 5,171,906 valid rows. On 2026-12-22 the file had grown to 5,326,527 rows: 2.9 GB peak, 17 s.
- **Cost impact:** $0.

## D-030: The stop dimension keeps every stop from every GTFS feed (2026-12-03)

- **Problem:** The first DAG run after the gap then failed in `dbt_build`: about 82,000 travel-time and headway rows pointed to stops missing from `dim_stop`. MBTA's feed of 2026-12-01 ("Fall 2026 ... version D") removed 9 stop ids the previous feed had, including **Fairbanks Street** on the Green Line C branch (`70227`, `70228`, `place-fbkst`) and 6 commuter-rail stop ids. Silver kept only the newest feed, so a year of history at Fairbanks lost its stop.
- **Options:** (a) relax the relationship tests (hides real breakage); (b) add "unknown" placeholder stops from the facts (no names or locations); (c) build stops from every GTFS feed in bronze, which is immutable and still holds each one.
- **Choice:** (c). New silver table `gtfs_stops_history`: the stops of every ingested feed, the newest version of each `stop_id`, with `in_current_feed`. It is rebuilt only when a new feed arrives. `dim_stop` reads it and exposes `in_current_gtfs`; `gtfs_stops` stays the current feed for everything schedule-based.
- **Verified:** on 42 real days plus the 2026-12-01 feed, the same relationship test went from 9,163 orphan rows to 0, `dbt build` passed 103/103, and Fairbanks Street kept its name with `in_current_gtfs = false`. A silver test covers two feeds where the newer one drops a stop.
- **Cost impact:** $0.

## D-031: Daily ingest catches up after a break (2026-12-22)

- **Problem:** `transitiq_daily` fetches the last 7 days of LAMP subway history and 14 days of weather. Twice the laptop was off for about three weeks, and each time the days before that window would have been skipped for good; both times they were fetched by hand.
- **Choice:** `transitiq-ingest lamp-subway|weather --catch-up` also starts from the newest day (or month) already ingested, when that is older than the window, up to 400 days back. The daily DAG passes it for both. Days already in bronze are still skipped by their checkpoints, so a normal day costs nothing extra.
- **Verified:** live against LAMP: with bronze ending 2026-12-08, `lamp-subway --days 2 --catch-up` on 2026-12-22 started at 2026-12-08 and fetched the 13 missing days (549,646 rows); a second run fetched nothing.
- **Cost impact:** $0.

## D-032: The API: FastAPI on gold tables and an exported model, keyed but open (2026-12-22)

- **Problem:** Phase 8 needs a backend for the app and a public API: the Leave-By Planner, reliability numbers, live MBTA data, with keys and rate limits, on free hosting.
- **Data access:** the API reads only what `transitiq-gold publish` writes to Postgres (local Docker or Neon) and a model export; never the DuckDB warehouse, which lives on the laptop and allows one writer at a time. Every query is parameterised; gold is only read. The `api` schema holds hashed API keys and a request log.
- **Planner:** `transitiq-ml export` (also the weekly DAG's last step) packages the four boosters, their metadata and calibration report, a **schedule profile** (scheduled ride time, headway, segments and branches per station pair, day type and hour, from the training rows) and **typical line conditions** per hour. The API finds the platform time t with t + q(t) = arrive_by - walk_from by fixed-point iteration (q depends on t through hour, weather and alerts), and reports the timetable's answer next to it. Inputs at prediction time: `gold.dim_date` (holidays), the Open-Meteo forecast (cached 30 min), MBTA alerts active at t (cached 60 s; works without a key at MBTA's lower anonymous limit), and typical recent conditions, because recent delays are unknown for a future trip. Missing inputs are passed as missing. Only direct trips on one subway line; transfers later.
- **Live proxy:** MBTA V3 predictions, vehicles and alerts through an in-memory TTL cache (20 / 10 / 60 s) that collapses concurrent misses into one upstream call and serves a recent stale copy if the MBTA fails.
- **Keys and limits:** every `/v1` endpoint works anonymously at 30 requests/minute per IP (so the docs' "try it" works); an `X-API-Key` gets its own limit (300 by default). Keys are shown once and stored as SHA-256. Limits are in memory: right for one free-tier instance, not for several.
- **Image:** `api/Dockerfile` installs only `requirements-api.txt` plus the two small ML modules the planner imports, not Airflow, dbt or PyIceberg. A test keeps the shared pins (LightGBM, numpy, pandas, pyarrow, psycopg, tzdata) equal to the pipeline's, so a model trained by the pipeline always loads in the API.
- **Found while building it:** the first load test crashed on a station pair whose profile had no scheduled headway at that hour (the first train of the day); each schedule value now falls back to the nearest match that has it, and the timetable comparison is omitted rather than failing. Ghost-trip counts follow the gold mart: canceled trips were announced, so they are not "judged".
- **Measured:** p95 111 ms for the planner and under 17 ms for the reliability endpoints, server side (METRICS.md).
- **Cost impact:** $0 (local Docker now; Render's free tier in Phase 12).

## D-033: Training rows cover every station pair (fix to D-027) (2026-12-22)

- **Problem:** Building the planner showed it could not answer Davis to Park Street. The dataset query picked each simulated rider's destination by `hash(destination || seed)`, which does not depend on the trip or the origin, so every origin always got the same 2-3 destinations: 603 station pairs in 42 days, and the Phase 7 full-year model never saw most real trips.
- **Choice:** hash the trip, vehicle, origin and destination together. Same 42 days: 2,836 pairs, every pair on the Orange and Blue lines. Held-out calibration stayed on target (90.5% of trips under the 90% estimate); pinball loss is 7-25% lower than the schedule's. On only 21 training days the Blue Line's 90% estimate was too cautious and 5.5% worse than the schedule; on the full year it is 14.7% better (91.2% of trips under it).
- **Full-year result (laptop, 2026-12-22):** 1,191,279 rows, 3,180 station pairs; on 60 held-out days 89.9% of trips fell under the 90% estimate (schedule: 83.9%) and pinball loss was 8.5-30.4% lower than the schedule's. The earlier Phase 7 numbers stay in METRICS.md, marked superseded.
- **Cost impact:** $0.

## D-034: The web app: Next.js server components, NextAuth with GitHub or a demo account (2026-12-22)

- **Problem:** Phase 9 needs sign-in, saved commutes and the planner, line, station, map, accessibility and ghost-trip pages, hostable free (Vercel) and without exposing the API key or anyone's commute.
- **Choice:** Next.js 16 (App Router), React 19, Tailwind 4. Pages are server components that call the TransitIQ API with a server-side key (`TRANSITIQ_API_KEY`), so the browser never talks to the API; the only browser-side calls are the two live reads (predictions, vehicles), through a small allow-listed proxy route. Pages render per request (the API is not reachable at build time), while data is cached per fetch (reliability 5 minutes, live 10-20 seconds).
- **Sign-in:** NextAuth 4.24 (the stable Auth.js line for Next.js; v5 is still beta) with JWT sessions and no user table. Providers: GitHub OAuth (free) and an optional demo account switched on only by `DEMO_LOGIN_PASSWORD` (compared in constant time), for local use and the Phase 12 demo. No email/password sign-up, so no passwords to store.
- **Saved commutes (spec J):** Postgres `app.commutes`, keyed by the provider-qualified user id, validated with zod (station ids, times, days, walk minutes, confidence), at most 20 per user, read and written only for the signed-in owner, exportable as JSON and deletable one by one or all at once. The public API never serves them. Each commute shows the planner's answer for its next matching day, computed in Boston time by calendar date so daylight-saving changes cannot skip a day.
- **Map:** Leaflet with OpenStreetMap tiles (free, attribution shown), vehicles refreshed every 15 s, zoomed to the vehicles on first load.
- **Found while testing:** if Postgres was down on the first request, the app cached the failed schema setup and kept failing after Postgres came back; the setup now retries. The map's only overnight train sat just off-screen at a terminus, hence the zoom-to-vehicles.
- **Cost impact:** $0 (local Docker now; Vercel's free tier in Phase 12).


## D-035: Trips with changes, the network on the map, and an installable app (2026-12-22)

- **Problem:** First real use of Phase 9 showed the gaps. The planner only did direct trips on one line (Longwood Medical Area to Alewife needs Green, then Red at Park Street); the Green Line was one line, not B, C, D and E; the map showed bare dots on busy tiles; the line charts were not readable without explanation; station search needed the exact name; and the app could not be installed on a phone.
- **Trips with changes:** a shortest-path search over the station pairs in the model's schedule profile (`api/.../trips.py`): ride cost = median scheduled ride + half the scheduled headway, plus 3 minutes per change of train, at most 4 trains. Each leg is solved backwards from the arrival time with the Phase 8 fixed-point method, so every leg gets the chosen confidence and the whole trip is at least that reliable (the sum of 90% quantiles is never below the 90% quantile of the sum); the summary says "at least 90%". Changes between branches of one line (Heath Street to Riverside: E to Copley, then D; Ashmont to Braintree at JFK/UMass) are allowed. Two data quirks found on real data: a few pairs appear under both direction ids (one or two mislabelled riders), so the graph keeps the direction most riders took; and where the training rows lack an exact pair, consecutive pieces on the same train are merged into one ride, timed piece by piece (two waits instead of one: slightly cautious, never optimistic).
- **Green Line branches:** the model knows the trunk ("Green"); `transitiq-ml export` now also writes `pairs.parquet`, the branches riders actually took between each pair (`route_taken`, kept at 5% or more of riders). A trip says "Green Line E" or "take any B, C or D train".
- **"When is it best to go?":** `/v1/planner/sweet-spot` plans the same trip for every 15 minutes in a window of up to 24 arrival times (cached 10 minutes). The page streams it in after the trip, so the answer never waits for the chart.
- **Network:** `/v1/network/routes` (every MBTA route: subway, Green branches, Silver Line, buses, Commuter Rail, ferries) and `/v1/network/routes/{id}` (track shapes decoded from the V3 polylines and ordered stations of the canonical patterns; buses have none, so the most typical ones, and only the route's own patterns, because `filter[route]` also returns interlined routes). Cached a day. Live vehicles accept several routes at once, so the whole-subway map costs one upstream call per refresh.
- **Live status and step-free warnings:** `/v1/live/status` ranks each subway line from active alerts: major (suspension, shuttle), delays, notice (a closed station, a detour; a long-term closure is not an outage), normal. `/v1/live/accessibility` lists elevator, escalator and access alerts by station; trips flag any at their stations.
- **Map tiles:** CARTO's light basemap now requires an API key, so the map uses OpenStreetMap's standard tiles (free, attributed, browser traffic within their usage policy) shown in greyscale, so the line colours and vehicles stand out.
- **Line grades:** segment on-time rates are 96-99% on every line, so they cannot tell lines apart. Grades use headway adherence (share of trains within 1.5x the scheduled gap): A 90%+, B 85%+, C 80%+, D 75%+, F below. Charts are one bar per service hour with labelled axes and a plain-language summary.
- **Installable app (PWA):** web manifest, icons, and a service worker: pages network-first with the last copy or an offline page when the network is gone; hashed static files cache-first; live data and the API proxy never cached. An install prompt on Chrome, Edge and Android, and "Share, Add to Home Screen" instructions on iPhone, shown after 25 seconds and dismissible for good. A bottom tab bar on phones.
- **Scope kept honest:** the leave-by model stays subway-only, because LAMP history is subway-only; buses, Silver Line, Commuter Rail and ferries are live-only (map, arrivals). Our own collector records them, so a bus model can be trained later.
- **Cost impact:** $0.

## D-036: Route options, "leave now", and a quieter app (2026-12-22)

- **Problem:** Using Phase 9.5 showed the planner offered one route and only "arrive by"; most trips start with "I'm leaving now". Pages carried paragraphs of explanation riders do not read, My trips left half the screen empty, station arrivals mixed both directions in one list, and the Ghost trips page did not help a rider plan anything.
- **Route options:** `/v1/planner/trips` returns up to 3 ways, best first. Alternatives are the best path re-planned without each of its change stations and without each of its lines (a simple form of the k-shortest-paths idea), each timed by the model like any trip, dropped if much slower than the best (more than 1.5x + 10 min), labelled Best / Fewer changes / Alternative.
- **Leave now / leave at:** the model plans backwards from an arrival time, so "leave at T" searches for the earliest arrival whose leave-by time is not before T: start from a guess, move it by how far the leave-by time missed, settle within a minute in 3-4 plans.
- **Buses in the planner:** not added. There is no bus history to time a bus leg reliably (D-027, D-035), and a mixed trip timed by the schedule alone would undo the point of the planner. Buses stay on the map and in live arrivals.
- **Interface:** the planner form is From / To / Leave now, Leave at or Arrive by / day and time, with walking and margin ("Normal", "Safe", "Extra safe") folded away on the home screen. Explanations ("How this works", what a percentage means, chart captions) were cut to a line or removed. My trips lists trips beside the add form. Station arrivals are two columns, one per direction (Westbound / Eastbound on the Green Line, "To Alewife" elsewhere). The Ghost trips page and links were removed from the web app; the API endpoints and the data stay.
- **Cost impact:** $0.

## D-037: Door to door on the whole network, buses included; a departure board that reads right (2026-12-22)

- **Problem:** Riders plan from a flat to a temple, not from station to station, and most MBTA trips involve a bus. The planner only knew subway stations; buses had no page of their own; station pages lost their trains: at Kenmore, Ashmont and Government Center the 12 predictions the app asked for were all timeless bus rows, because the V3 API sorts rows without times first.
- **Router:** RAPTOR (Delling, Pajor, Werneck 2012) over the MBTA's own schedule (GTFS: subway, bus, Silver Line, Commuter Rail, ferry), in `api/.../transit/`. Each round adds one vehicle; between rounds riders may walk up to 400 m to another stop; from the start and to the end up to 1.2 km. Walking is straight-line distance x 1.25 at 1.3 m/s. A change at the same stop takes at least a minute. The Pareto set (fastest trip for each number of vehicles) plus the search re-run without each route of the fastest trip gives the options, best first, ranked with each change costing 4 minutes, keeping those within 20 minutes, one more change and 12 more minutes of walking of the best. Green Line branches between the same two stations count as one option. "Arrive by" is a binary search on the departure minute, done for the best trip and each alternative. A routing engine such as OpenTripPlanner was considered: it needs a JVM, an OpenStreetMap street graph and several GB of memory, too much for a free host; this router needs ~240 MB and answers in ~0.2 s ("leave at") to ~1.7 s ("arrive by").
- **Schedule:** the API downloads `MBTA_GTFS.zip` itself (on start and when a day old) into a `gtfs` volume and compacts its 4.4 million stop times into integer arrays (24 s, peaks ~900 MB, so fine on the laptop; Phase 12 will build it elsewhere for a 512 MB host). Each service day's timetable (today's trips plus yesterday's that run past midnight) is built in ~0.1 s and cached. Writes are atomic and loads serialised, after a test caught a load reading a half-written file.
- **Reliability:** trips are timed by the schedule, like a maps app. Subway legs also get the Leave-By model's spread (chosen quantile minus median) for that station pair and hour, and their sum gives "to be safe, leave by". Bus, Silver Line and Commuter Rail legs have no model (no public history) and are shown as scheduled; when leaving now, the first ride shows its live departures.
- **Places:** "lat, lon"; Google Maps links (coordinates read from the URL; short links followed, only to Google hosts); an MBTA station or stop name; otherwise OpenStreetMap's Nominatim, bounded to the MBTA area, at most one lookup a second, no type-ahead (their usage policy), cached a day. Ambiguous addresses offer the other matches. Photon (komoot) was tried and was not reachable from the build environment; Nominatim lacks some places of worship by name, so a pasted Google Maps pin is the reliable way to give an exact place.
- **Picking stops instead of addresses:** riders did not want to fetch Google Maps links. The From and To boxes suggest every MBTA station and stop as you type, from the schedule itself (6,209 names, subway to ferry; replacement shuttles left out; ~1-3 ms per lookup), each with the routes serving it, so "burlington" offers the 350's stops on Burlington Mall Road. Matching treats ave/avenue, st/street, sq/square, mass/massachusetts alike and knows nicknames (LMA, DTX, Gov Center, MGH, Logan). Type-ahead is fine here because it is our own data, not Nominatim.
- **Departure board:** predictions are fetched in full (up to 150), rows without a time and skipped stops dropped, trips ending at the stop left out (nobody boards them), sorted by time, each with its route's name, colour, kind and direction name. Pages group them as riders read a board: each subway line with its two directions side by side (Green: Westbound / Eastbound), then Silver Line, Commuter Rail, buses and ferries. Station headers show every route serving the station (V3 `/routes?filter[stop]`).
- **Buses:** `/buses` (search by number or place, Silver Line, the MBTA's frequent routes, all routes) and `/buses/[id]` (map with live vehicles, alerts, stops in order for each direction; tap a stop for its next buses).
- **Cost impact:** $0 (MBTA feed and Nominatim are free; the router runs in the API process).


## D-038: One planner, MBTA stop to MBTA stop (2026-12-23)

- **Problem:** Two planners ("Anywhere" and "Subway stations") were one too many, and typing addresses or fetching Google Maps links was not how riders wanted to plan: they think in stops. Address lookup also depended on an outside service (Nominatim) that did not know many places by name.
- **Choice:** one planner whose From and To are MBTA places: a station (all its platforms) or a bus stop group (stops with the same name within 300 m, usually both sides of a street; same-named stops in other towns stay separate and show their town). Suggestions come from the schedule as you type, each with the routes serving it. Focusing From asks for the browser's location once and lists the five closest places within a 10-minute walk (800 m) with walking minutes; the location is sent to our API for that answer only, rounded to ~10 m, and never stored or logged. Address lookup (Nominatim), Google Maps links and coordinates were removed, from the web app and the API.
- **Routing:** trips start and end at the chosen place's stops, plus stops within about 250 m (4 minutes' walk), so picking the wrong side of the street still finds the bus; the walk is shown. Up to 5 vehicles (was 4): 100 random stop pairs went from 16 with no option, to 7 with the nearby stops, to 1 with five vehicles. Options that are another option plus an extra vehicle (a bus for one stop before the same train) are dropped, and an alternative may be up to a quarter of the trip slower on long trips (was 20 minutes flat). Consecutive walks are shown as one.
- **Advanced settings:** walk to the first station, walk after the last one, and margin (normal / safe / extra safe), folded away by default. Walking shifts the search and appears as the first and last legs; margin sets which model quantile gives subway legs their safety buffer.
- **Kept from the subway planner:** "When is it best to go?" now works for any trip (`/v1/journeys/best-time`, the latest departure for each arrival time, each search narrowed by the previous answer: 1.6 to 3.5 s for 9 points, streamed in after the trip), elevator warnings, Green Line branch chips, and "to be safe, leave by". My trips uses the same planner and accepts any station or stop; saved subway trips keep working (station ids are place ids). The `/v1/planner/*` subway endpoints stay in the API.
- **Speed:** the router reads each pattern's stops and a boarded trip's times as Python lists and finds the next departure by binary search on sorted departure columns: 96 to 43 ms per search on a long trip.
- **Cost impact:** $0, and one fewer outside service.


## D-039: Commute Guard: push and email before a saved trip goes wrong (2026-12-23)

- **Problem:** Spec phase 10: riders should not have to open the app to learn their commute is broken. They need a warning early enough to act, with what to do instead, without noise.
- **What is checked, and when:** every 15 minutes, each guarded trip whose usual safe leave-by time is 10 to 75 minutes away is planned like the app plans it, then checked against live MBTA alerts on the routes it uses and only on the part ridden: a shuttle between Ashmont and JFK says nothing to Park Street-Alewife, and a closed station matters only where you get on or off. Delays: leave earlier by the delay the alert names ("about 15 minutes", "10-20 minutes"; 10 if it names none), on top of the safe leave-by time. Suspensions, shuttles, cancellations, detours and closed stops: the trip is re-planned without that route and the rider is told the new way and time ("Instead: bus 39 → Orange. Leave by 7:52 AM."). Elevator outages at the stations used are added to a notice but never trigger one (many last for weeks).
- **No noise:** one notice per trip, day and set of alerts (a new alert can still produce a second one); nothing in the rider's quiet hours (default 10 pm to 6 am); a bell turns Guard off for one trip. Delays without any MBTA alert are not caught: the bus and Commuter Rail have no model, and the subway model's spread is already in the safe leave-by time.
- **Channels:** Web Push with VAPID keys (pywebpush; payload encrypted aes128gcm, TTL one hour; subscriptions the browser drops are forgotten), the service worker shows it and opens the re-planned trip when tapped. Email through Gmail SMTP with an app password (free, ~500 a day, no domain): disruption emails if chosen, and a Sunday 6 pm summary of each trip's leave-by times and closures planned in the next 7 days on its routes, with a one-click unsubscribe token. Resend was the alternative (needs a verified domain to email anyone else).
- **Where it runs:** the API, which already holds the timetable and the model, exposes token-protected internal endpoints (`/internal/guard/run`, `/weekly`, `/test`; hidden from the docs, 404 without `TRANSITIQ_GUARD_TOKEN`). Airflow calls them (`transitiq_commute_guard` every 15 minutes, `transitiq_weekly_digest` Sundays 6 pm Boston); GitHub Actions will in Phase 12. The web app owns the riders' rows (settings, device subscriptions) in the private `app` schema, and both create the same tables (a test compares them); the API writes only the notification log.
- **Privacy (spec J):** settings, devices and the notification log are private like trips: never served by the public API, included in the JSON export (devices without their keys), and removed by "Delete all my data". The email address is used only for Commute Guard.
- **Cost impact:** $0 (Web Push and Gmail are free at this volume).


## D-040: Ask TransitIQ: plain-English questions over the public data, read-only (2026-12-24)

- **Problem:** Spec phase 11: a Gemini SQL agent with a read-only role, an evaluation question set and rate limits, with the evaluation recorded honestly. Riders and reviewers should be able to ask "which line is most on time in the evening rush?" and get a number they can check.
- **Model:** Gemini Flash-Lite (`gemini-3.5-flash-lite`, the current Flash-Lite listed by the API; `gemini-2.5-flash-lite` is no longer offered to new keys), free tier, temperature 0, through Gemini's OpenAI-compatible endpoint with plain `httpx`: no Google SDK, and any compatible model can be swapped in with `TRANSITIQ_ASK_MODEL` / `TRANSITIQ_ASK_BASE_URL`.
- **Flow:** the model gets the question plus a written description of ten public gold tables (routes, stops, dates, 15-minute buckets, weather, both reliability marts, bunching events, alerts, elevator outages) and rules (schema-qualified names, weighted averages, station vs platform, percentages) and replies with JSON: one SELECT, or `null` with a reason when the data cannot answer (live arrivals, fares, the future, anything about users). If the query is rejected by the check or by Postgres, the error goes back once for a fix. A second call turns at most 30 result rows into 1-3 plain sentences. The page always shows the rows and the SQL under the answer. At most 3 model calls per question.
- **Three walls, so a bad or manipulated query cannot hurt anything:** (1) `sqlglot` parses the query: exactly one SELECT, only the ten `gold.*` tables (plus its own CTEs), no `SELECT INTO`, locks, or functions that run SQL text, touch files, sleep or change settings. (2) A dedicated role `transitiq_ask` (`transitiq-api ask-role`): `SELECT` on gold only, no rights on `app` (riders' trips, devices, emails) or `api` (keys), read-only by default, 5 s statement timeout, 5 connections; default privileges keep it working when the nightly publish re-creates the tables. The API checks the role at start-up (not superuser, no write or create rights anywhere, nothing readable outside gold) and keeps Ask off if it fails, for example when someone points it at the owner role. (3) Each query runs in a `READ ONLY` transaction through a server-side cursor (which only accepts a query), with at most 200 rows fetched.
- **Privacy (spec J):** only the question text and the public schema reach Google; never trips, settings, location or identity. The log (`api.ask_log`) keeps status, time, model calls and tokens, not the question or who asked. The web app sends the API an HMAC of the user id (or IP) so the API can count per person without knowing who it is.
- **Limits (free tier):** per person 3 questions a minute and 20 a day; for everyone 150 model-answered questions a day, counted per Pacific day (when Gemini's free quota resets) and rebuilt from the log after a restart; identical questions are answered from a 6-hour cache at no cost. A model outage or quota error is not charged to the person. The free tier's own limits are not published consistently and change, so these are set conservatively and are configurable.
- **Evaluation:** 52 questions (`api/.../ask/eval_questions.json`): 38 "dev" questions (33 to answer, 5 to refuse) and 14 held-out ones (12 + 2) written before the prompt was tuned. Each answerable question has a reference query; the agent's rows (not its wording) are compared by fixed rules: same values within 1% or rounding, allowing rate vs percent and seconds vs minutes, row order only where the question asks for a ranking. Refusal questions pass when the agent does not answer with data. No model grades another model. Results: [METRICS.md](../METRICS.md), raw outcomes in `docs/ask_eval/`.
- **Honest notes:** the first run found three scoring mistakes of ours (two reference queries returned ids where names were asked for; a ranking with a tie); they were fixed and the first run re-scored from its saved SQL. The prompt was then improved once using only dev-set mistakes; the held-out set was scored before and after. The set is small and the data is the sandbox sample, so the numbers are indicative, not a benchmark.
- **Cost impact:** $0 (Gemini free tier; about 2,700 input tokens per question).
