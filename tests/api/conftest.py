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
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "attributes": {
                                "arrival_time": "2026-12-24T08:01:00-05:00",
                                "departure_time": "2026-12-24T08:02:00-05:00",
                                "direction_id": 0,
                                "status": None,
                                "schedule_relationship": None,
                            },
                            "relationships": {
                                "route": {"data": {"id": "Red"}},
                                "trip": {"data": {"id": "t1"}},
                                "vehicle": {"data": {"id": "v1"}},
                            },
                        }
                    ],
                    "included": [
                        {"type": "trip", "id": "t1", "attributes": {"headsign": "Ashmont"}}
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
                                "active_period": [{"start": "2026-12-24T00:00:00-05:00"}],
                            },
                        }
                    ]
                },
            )
        if path == "/vehicles":
            return httpx.Response(200, json={"data": []})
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
def make_client(model_dir, upstream):
    """Build a TestClient; pass database_url=None for an app without Postgres."""
    pytest.importorskip("fastapi")
    import httpx
    from fastapi.testclient import TestClient
    from transitiq_api.config import Settings
    from transitiq_api.main import create_app

    clients = []

    def make(database_url=None, anon_rpm=1000, **over):
        settings = Settings(
            database_url=database_url,
            model_dir=model_dir,
            anon_rate_per_minute=anon_rpm,
            mbta_base_url="https://mbta.test",
            weather_url="https://weather.test/v1/forecast",
            **over,
        )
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
