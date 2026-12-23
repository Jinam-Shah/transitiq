"""Fixtures for the API tests.

model_dir   a small model export trained on synthetic journeys (needs LightGBM)
pg_url      a throwaway Postgres database with the gold fixture (needs TEST_POSTGRES_URL)
upstream    a fake MBTA V3 API + Open-Meteo, counting the calls that reach it
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import pytest

# The API needs FastAPI, LightGBM, numpy and pandas: installed in CI and the Docker images,
# not in the Windows dev venv, where these tests skip (like the ML tests, D-027).
STATIONS = ["s0", "s1", "s2", "s3"]


def synthetic_journeys(n: int = 6000, seed: int = 3):
    """Red line s0 -> s3: wait ~ U(0, headway) + ride 120 s per stop, twice as slow 7:30-9."""
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    rng = np.random.default_rng(seed)
    o = rng.integers(0, 3, n)
    d = o + rng.integers(1, 4 - o)
    hour = rng.uniform(5, 23, n)
    headway = np.where((hour > 7) & (hour < 10), 300.0, 600.0)
    segments = (d - o).astype(float)
    ride = 120.0 * segments
    rush = np.where((hour > 7.5) & (hour < 9), 2.0, 1.0)
    journey = rng.uniform(0, headway) + ride * rush * rng.lognormal(0, 0.1, n)
    days = pd.date_range("2026-10-01", periods=40, freq="D").date
    return pd.DataFrame(
        {
            "service_date": np.repeat(days, n // 40 + 1)[:n],
            "line": "Red",
            "origin": [STATIONS[i] for i in o],
            "destination": [STATIONS[i] for i in d],
            "day_type": "weekday",
            "direction_id": 0,
            "sched_ride_s": ride,
            "sched_headway_trunk_s": headway,
            "sched_headway_branch_s": np.nan,
            "routes_serving": 1,
            "segments": segments,
            "hour_local": hour,
            "day_of_week": 3,
            "is_holiday": 0,
            "temperature_c": 5.0,
            "precipitation_mm": 0.0,
            "snowfall_cm": 0.0,
            "snow_depth_m": 0.0,
            "wind_gusts_kmh": 20.0,
            "recent_ride_ratio": 1.0,
            "recent_headway_ratio": 1.0,
            "recent_segments": 100,
            "delay_alerts": 0,
            "disruption_alerts": 0,
            "alert_max_severity": 0,
            "journey_s": journey.round(),
        }
    )


@pytest.fixture(scope="session")
def model_dir(tmp_path_factory) -> Path:
    pytest.importorskip("lightgbm")
    from transitiq_pipelines.ml import model as m
    from transitiq_pipelines.ml.export import schedule_profile, typical_conditions

    df = m.add_derived(synthetic_journeys())
    split = m.time_split(df, test_days=5, cal_days=5, valid_days=5)
    cats = m.learn_categories(split.train)
    models = m.train_quantiles(split.train, split.valid, cats, max_rounds=80)
    out = tmp_path_factory.mktemp("export")
    for q, booster in models.items():
        booster.save_model(str(out / f"q{round(q * 100)}.txt"))
    meta = {
        "quantiles": [0.5, 0.8, 0.9, 0.95],
        "categories": cats,
        "conformal_log_offsets": [0.0, 0.0, 0.0, 0.0],
    }
    (out / "meta.json").write_text(json.dumps(meta))
    card = {"coverage": 0.9, "pinball_improvement": 0.1}
    report = {
        "split": {"test": {"from": "2026-11-05", "to": "2026-11-09", "days": 5, "rows": 1}},
        "test": {"calibrated": {k: card for k in ("q50", "q80", "q90", "q95")}},
    }
    (out / "report.json").write_text(json.dumps(report))
    (out / "manifest.json").write_text(json.dumps({"run": "test-run", "station_pairs": 6}))
    schedule_profile(df).to_parquet(out / "profile.parquet", index=False)
    typical_conditions(df).to_parquet(out / "typical.parquet", index=False)
    return out


@pytest.fixture(scope="session")
def pg_url():
    base = os.environ.get("TEST_POSTGRES_URL")
    if not base:
        pytest.skip("TEST_POSTGRES_URL not set (runs in CI and Docker)")
    import psycopg

    name = f"tiq_api_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = base.rsplit("/", 1)[0] + "/" + name
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute((Path(__file__).parent / "gold_fixture.sql").read_text())
    yield url
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


def _stop(stop_id, name, parent=None, lat=42.35, lon=-71.06):
    rel = {"parent_station": {"data": {"id": parent, "type": "stop"} if parent else None}}
    attrs = {"name": name, "latitude": lat, "longitude": lon, "wheelchair_boarding": 1}
    return {"type": "stop", "id": stop_id, "attributes": attrs, "relationships": rel}


# One pattern: platform 70075 (Park Street) then 70077 (Downtown Crossing), shape = Google's
# polyline example (three points).
ROUTE_PATTERNS = {
    "data": [
        {
            "id": "Red-1-0",
            "attributes": {"name": "Alewife - Ashmont", "direction_id": 0, "sort_order": 1},
            "relationships": {"representative_trip": {"data": {"id": "t-red", "type": "trip"}}},
        }
    ],
    "included": [
        {
            "type": "trip",
            "id": "t-red",
            "attributes": {"headsign": "Ashmont", "direction_id": 0},
            "relationships": {
                "shape": {"data": {"id": "sh1", "type": "shape"}},
                "stops": {
                    "data": [
                        {"id": "70075", "type": "stop"},
                        {"id": "70077", "type": "stop"},
                    ]
                },
            },
        },
        {"type": "shape", "id": "sh1", "attributes": {"polyline": "_p~iF~ps|U_ulLnnqC_mqNvxq`@"}},
        _stop("70075", "Park Street", "place-pktrm"),
        _stop("70077", "Downtown Crossing", "place-dwnxg"),
        _stop("place-pktrm", "Park Street", lat=42.3564, lon=-71.0624),
        _stop("place-dwnxg", "Downtown Crossing", lat=42.3555, lon=-71.0602),
    ],
}


def tiny_gtfs(path: Path) -> Path:
    """A two-route feed: bus 1 (A -> B -> C) and the Red Line (C1 -> D), every 10 minutes.

    A is at the origin used in the tests; stop C (the bus) and platform C1 (the train) are
    150 m apart, so a change needs a short walk; D is at the destination. Stops are about a
    kilometre apart, too far to walk the whole way."""
    import zipfile

    def csv(*rows):
        return "\n".join(rows) + "\n"

    files = {
        "agency.txt": csv(
            "agency_id,agency_name,agency_url,agency_timezone",
            "1,MBTA,https://mbta.com,America/New_York",
        ),
        "stops.txt": csv(
            "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,wheelchair_boarding",
            "A,Stop A,42.3000,-71.1000,0,,1",
            "B,Stop B,42.3100,-71.1000,0,,1",
            "C,Stop C,42.3200,-71.1000,0,,1",
            "place-c,Central C,42.3205,-71.0990,1,,1",
            "C1,Central C,42.3210,-71.0985,0,place-c,1",
            "place-d,Downtown D,42.3500,-71.0700,1,,1",
            "D1,Downtown D,42.3500,-71.0700,0,place-d,1",
        ),
        "routes.txt": csv(
            "route_id,route_short_name,route_long_name,route_type,route_color,route_text_color",
            "1,1,Bus one,3,FFC72C,000000",
            "Red,,Red Line,1,DA291C,FFFFFF",
        ),
        "calendar.txt": csv(
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
            "start_date,end_date",
            "all,1,1,1,1,1,1,1,20260101,20271231",
        ),
        "calendar_dates.txt": csv("service_id,date,exception_type"),
    }
    trips = ["route_id,service_id,trip_id,trip_headsign,direction_id"]
    times = ["trip_id,arrival_time,departure_time,stop_id,stop_sequence"]

    def hhmm(m):
        return f"{m // 60:02d}:{m % 60:02d}:00"

    for k in range(6 * 6, 22 * 6):  # 6:00 to 22:00
        m = k * 10
        trips.append(f"1,all,bus{k},Stop C,0")
        times += [
            f"bus{k},{hhmm(m)},{hhmm(m)},A,1",
            f"bus{k},{hhmm(m + 4)},{hhmm(m + 4)},B,2",
            f"bus{k},{hhmm(m + 8)},{hhmm(m + 8)},C,3",
        ]
        trips.append(f"Red,all,red{k},Downtown D,1")
        times += [
            f"red{k},{hhmm(m + 5)},{hhmm(m + 5)},C1,1",
            f"red{k},{hhmm(m + 15)},{hhmm(m + 15)},D1,2",
        ]
    files["trips.txt"] = "\n".join(trips) + "\n"
    files["stop_times.txt"] = "\n".join(times) + "\n"
    with zipfile.ZipFile(path, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return path


@pytest.fixture(scope="session")
def gtfs_zip(tmp_path_factory) -> Path:
    return tiny_gtfs(tmp_path_factory.mktemp("gtfs") / "tiny.zip")


class Upstream:
    """Fake MBTA V3 + Open-Meteo. `calls` counts requests per path."""

    def __init__(self):
        self.calls: dict[str, int] = {}
        self.fail = False

    def handler(self, request):
        import httpx
        import pandas as pd

        path = request.url.path
        self.calls[path] = self.calls.get(path, 0) + 1
        if self.fail:
            return httpx.Response(503)
        if path == "/predictions":

            def pred(route, trip, arrival, departure, direction=0, rel=None):
                return {
                    "attributes": {
                        "arrival_time": arrival,
                        "departure_time": departure,
                        "direction_id": direction,
                        "status": None,
                        "schedule_relationship": rel,
                    },
                    "relationships": {
                        "route": {"data": {"id": route}},
                        "trip": {"data": {"id": trip}},
                        "vehicle": {"data": {"id": "v-" + trip}},
                    },
                }

            red = {"color": "DA291C", "type": 1, "direction_destinations": ["Ashmont", "Alewife"]}
            bus = {"color": "FFC72C", "type": 3, "short_name": "21"}
            bus["direction_destinations"] = ["Forest Hills", "Ashmont"]
            return httpx.Response(
                200,
                json={
                    # the MBTA's sort puts rows without times first (D-037)
                    "data": [
                        pred("21", "b0", None, None),
                        pred("Red", "t2", "2026-12-24T08:09:00-05:00", None),
                        pred("21", "b1", None, "2026-12-24T08:05:00-05:00", 1),
                        pred("Red", "t1", "2026-12-24T08:01:00-05:00", "2026-12-24T08:02:00-05:00"),
                        pred("Red", "t3", "2026-12-24T08:03:00-05:00", None, rel="SKIPPED"),
                    ],
                    "included": [
                        {"type": "trip", "id": "t1", "attributes": {"headsign": "Ashmont"}},
                        {"type": "trip", "id": "b1", "attributes": {"headsign": "Ashmont"}},
                        {
                            "type": "route",
                            "id": "Red",
                            "attributes": {**red, "long_name": "Red Line"},
                        },
                        {"type": "route", "id": "21", "attributes": bus},
                    ],
                },
            )
        if path == "/alerts":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "a1",
                            "attributes": {
                                "effect": "DELAY",
                                "severity": 5,
                                "lifecycle": "NEW",
                                "header": "Red Line delays",
                                "active_period": [{"start": "2026-01-01T00:00:00-05:00"}],
                                "informed_entity": [{"route": "Red", "route_type": 1}],
                            },
                        },
                        {
                            "id": "a2",
                            "attributes": {
                                "effect": "ELEVATOR_CLOSURE",
                                "severity": 3,
                                "header": "Park Street elevator 804 unavailable",
                                "active_period": [{"start": "2026-01-01T00:00:00-05:00"}],
                                "informed_entity": [
                                    {"stop": "place-pktrm", "route": "Red", "facility": "804"},
                                    {"stop": "place-pktrm", "route": "Green-B"},
                                ],
                            },
                        },
                    ]
                },
            )
        if path == "/routes":
            route = {"color": "DA291C", "text_color": "FFFFFF", "type": 1, "sort_order": 10010}
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "Red", "attributes": {**route, "long_name": "Red Line"}},
                        {
                            "id": "742",
                            "attributes": {
                                **route,
                                "type": 3,
                                "short_name": "SL2",
                                "long_name": "Design Center - South Station",
                                "color": "7C878E",
                                "sort_order": 10051,
                            },
                        },
                        {
                            "id": "39",
                            "attributes": {
                                **route,
                                "type": 3,
                                "short_name": "39",
                                "long_name": "Forest Hills - Back Bay Station",
                                "color": "FFC72C",
                                "sort_order": 50390,
                            },
                        },
                    ]
                },
            )
        if path == "/route_patterns":
            if request.url.params.get("filter[route]") == "Nope":
                return httpx.Response(200, json={"data": []})
            canonical = request.url.params.get("filter[canonical]") == "true"
            if request.url.params.get("filter[route]") == "39":
                if canonical:
                    return httpx.Response(200, json={"data": []})  # buses have no canonical
                common = ROUTE_PATTERNS["data"][0]
                common = {**common, "attributes": {**common["attributes"], "typicality": 1}}
                common["relationships"] = {
                    **common["relationships"],
                    "route": {"data": {"id": "39", "type": "route"}},
                }
                rare = {**common, "id": "39-rare"}
                rare["attributes"] = {**common["attributes"], "typicality": 3}
                other = {**common, "id": "38-interlined"}  # another route's pattern
                other["relationships"] = {
                    **common["relationships"],
                    "route": {"data": {"id": "38", "type": "route"}},
                }
                data = [other, rare, common]
                return httpx.Response(200, json={**ROUTE_PATTERNS, "data": data})
            return httpx.Response(200, json=ROUTE_PATTERNS)
        if path == "/vehicles":
            routes = request.url.params.get("filter[route]", "").split(",")
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": f"v-{r}",
                            "attributes": {"latitude": 42.35, "longitude": -71.06, "bearing": 90},
                            "relationships": {"route": {"data": {"id": r, "type": "route"}}},
                        }
                        for r in routes
                        if r != "Nothing"
                    ]
                },
            )
        if path == "/search":  # Nominatim
            q = request.url.params.get("q", "").lower()
            if "nowhere" in q:
                return httpx.Response(200, json=[])
            return httpx.Response(
                200,
                json=[
                    {
                        "display_name": "Home Street, Boston, United States",
                        "lat": "42.3001",
                        "lon": "-71.1001",
                    },
                    {
                        "display_name": "Home Street, Quincy, United States",
                        "lat": "42.25",
                        "lon": "-71.0",
                    },
                ],
            )
        if path.startswith("/maps"):  # a Google short link
            loc = "https://www.google.com/maps/place/Downtown+D/@42.3500,-71.0700,17z"
            return httpx.Response(302, headers={"location": loc})
        if path == "/v1/forecast":
            hours = pd.date_range("2026-12-23", periods=96, freq="h")
            return httpx.Response(
                200,
                json={
                    "hourly": {
                        "time": [h.strftime("%Y-%m-%dT%H:%M") for h in hours],
                        "temperature_2m": [1.0] * 96,
                        "precipitation": [0.0] * 96,
                        "snowfall": [0.0] * 96,
                        "snow_depth": [0.0] * 96,
                        "wind_gusts_10m": [15.0] * 96,
                    }
                },
            )
        return httpx.Response(404)


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def make_client(model_dir, upstream, gtfs_zip, tmp_path):
    """Build a TestClient; pass database_url=None for an app without Postgres."""
    pytest.importorskip("fastapi")
    import httpx
    from fastapi.testclient import TestClient
    from transitiq_api.config import Settings
    from transitiq_api.main import create_app

    clients = []

    def make(database_url=None, anon_rpm=1000, **over):
        options = {
            "model_dir": model_dir,
            "mbta_base_url": "https://mbta.test",
            "weather_url": "https://weather.test/v1/forecast",
            "gtfs_zip": gtfs_zip,
            "gtfs_dir": tmp_path / "gtfs",
            "nominatim_url": "https://nominatim.test",
            "geocoder_interval": 0.0,
            **over,
        }
        settings = Settings(database_url=database_url, anon_rate_per_minute=anon_rpm, **options)
        http = httpx.AsyncClient(transport=httpx.MockTransport(upstream.handler))
        client = TestClient(create_app(settings, http=http))
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for c in clients:
        try:
            c.__exit__(None, None, None)
        except RuntimeError:  # already closed by the test
            pass
