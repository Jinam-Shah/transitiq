"""TransitIQ API: building blocks, the planner, and every endpoint against a real Postgres."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta

import pytest

pytest.importorskip("fastapi")  # API deps: CI and Docker only, not the Windows dev venv
pytest.importorskip("pandas")

from transitiq_api.cache import TTLCache  # noqa: E402
from transitiq_api.mbta import alert_features  # noqa: E402
from transitiq_api.planner import (  # noqa: E402
    LOCAL,
    Conditions,
    Planner,
    PlannerError,
    calendar_fallback,
    clock,
)
from transitiq_api.ratelimit import RateLimiter  # noqa: E402
from transitiq_api.security import PREFIX, hash_key, new_key  # noqa: E402
from transitiq_api.weather import weather_at  # noqa: E402


# ---------- building blocks (no database) ----------
class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_cache_hits_coalesces_and_serves_stale_on_error():
    clk = Clock()
    cache = TTLCache(stale_factor=5, clock=clk)
    calls = []

    async def ok():
        calls.append(1)
        await asyncio.sleep(0.01)
        return len(calls)

    async def boom():
        raise RuntimeError("upstream down")

    async def scenario():
        # ten concurrent misses -> one upstream call
        results = await asyncio.gather(*[cache.get_or_set("k", 20, ok) for _ in range(10)])
        assert {r for r in results} == {(1, False)} and len(calls) == 1
        clk.t = 30  # expired, upstream failing: stale value instead of an error
        assert await cache.get_or_set("k", 20, boom) == (1, True)
        clk.t = 200  # too old to serve
        with pytest.raises(RuntimeError):
            await cache.get_or_set("k", 20, boom)

    asyncio.run(scenario())


def test_rate_limiter_window():
    clk = Clock()
    rl = RateLimiter(window_seconds=60, clock=clk)
    assert [rl.check("a", 2)[0] for _ in range(3)] == [True, True, False]
    allowed, remaining, retry = rl.check("a", 2)
    assert not allowed and remaining == 0 and 1 <= retry <= 61
    assert rl.check("b", 2)[0]  # other clients are independent
    clk.t = 61
    assert rl.check("a", 2) == (True, 1, 0)


def test_keys_are_random_and_only_hashes_are_kept():
    plain, prefix, digest = new_key()
    assert plain.startswith(PREFIX) and prefix == plain[:10] and len(plain) > 30
    assert digest == hash_key(plain) and plain not in digest
    assert new_key()[0] != plain


def test_alert_features_count_only_active_service_alerts():
    at = datetime(2026, 12, 24, 8, tzinfo=LOCAL)
    alerts = [
        {
            "effect": "DELAY",
            "severity": 4,
            "active_period": [{"start": "2026-12-24T07:00:00-05:00"}],
        },
        {
            "effect": "SHUTTLE",
            "severity": 7,
            "active_period": [{"start": "2026-12-26T00:00:00-05:00"}],
        },
        {"effect": "SUSPENSION", "severity": 6, "active_period": []},  # no period: active
        {"effect": "ELEVATOR_CLOSURE", "severity": 3, "active_period": []},  # not service
    ]
    assert alert_features(alerts, at) == {
        "delay_alerts": 1,
        "disruption_alerts": 1,
        "alert_max_severity": 6,
    }


def test_weather_lookup_by_utc_hour():
    from datetime import UTC

    forecast = {datetime(2026, 12, 24, 13, tzinfo=UTC): {"temperature_c": 2.0}}
    assert weather_at(forecast, datetime(2026, 12, 24, 8, 40, tzinfo=LOCAL)) == {
        "temperature_c": 2.0
    }
    assert weather_at(forecast, datetime(2026, 12, 25, 8, tzinfo=LOCAL)) is None
    assert weather_at(None, datetime(2026, 12, 25, 8, tzinfo=LOCAL)) is None


def test_clock_and_calendar_fallback():
    assert clock(datetime(2026, 1, 1, 8, 5)) == "8:05 AM"
    assert clock(datetime(2026, 1, 1, 0, 30)) == "12:30 AM"
    assert clock(datetime(2026, 1, 1, 17, 0)) == "5:00 PM"
    assert calendar_fallback(date(2026, 12, 26)) == (6, "saturday", 0)
    assert calendar_fallback(date(2026, 12, 23)) == (3, "weekday", 0)


# ---------- the planner ----------
def weekday(at: datetime) -> Conditions:
    return Conditions(day_of_week=3, day_type="weekday", is_holiday=0)


def test_planner_answers_and_is_consistent(model_dir):
    p = Planner(model_dir)
    arrive = datetime(2026, 12, 23, 13, 0, tzinfo=LOCAL)
    r = p.leave_by("s0", "s3", arrive, weekday, confidence=0.9, walk_to_minutes=5)
    leave = datetime.fromisoformat(r["leave_by"])
    platform = datetime.fromisoformat(r["be_on_platform_by"])
    q = r["journey_minutes"]
    assert q["p50"] <= q["p80"] <= q["p90"] <= q["p95"]
    assert platform - leave == timedelta(minutes=5)
    # be on the platform p90 minutes before the deadline (to the minute shown)
    assert abs((arrive - platform).total_seconds() / 60 - q["p90"]) <= 1
    assert r["line"] == "Red" and r["summary"].startswith(f"Leave by {clock(leave)}")
    # surer means earlier; walking from the station means earlier still
    r95 = p.leave_by("s0", "s3", arrive, weekday, confidence=0.95, walk_to_minutes=5)
    r50 = p.leave_by("s0", "s3", arrive, weekday, confidence=0.5, walk_to_minutes=5)
    assert r95["leave_by"] <= r["leave_by"] <= r50["leave_by"]
    walk = p.leave_by("s0", "s3", arrive, weekday, 0.9, walk_to_minutes=5, walk_from_minutes=10)
    assert datetime.fromisoformat(walk["leave_by"]) <= leave - timedelta(minutes=9)


def test_planner_learned_the_rush_hour(model_dir):
    """Synthetic rides are twice as slow 7:30-9:00, at the same headway as 9:00-10:00."""
    p = Planner(model_dir)
    early = p.leave_by("s0", "s3", datetime(2026, 12, 23, 9, 55, tzinfo=LOCAL), weekday)
    rush = p.leave_by("s0", "s3", datetime(2026, 12, 23, 8, 30, tzinfo=LOCAL), weekday)
    assert early["schedule"]["headway_minutes"] == rush["schedule"]["headway_minutes"]
    assert rush["journey_minutes"]["p50"] > early["journey_minutes"]["p50"] + 2


def test_planner_survives_missing_schedule_values(model_dir, tmp_path):
    """The first train of the day has no scheduled headway; a 500 in the load test (D-032)."""
    import shutil

    import pandas as pd

    export = tmp_path / "export"
    shutil.copytree(model_dir, export)
    prof = pd.read_parquet(export / "profile.parquet")
    prof.loc[prof["hour"] == 13, "sched_headway_s"] = float("nan")
    prof.to_parquet(export / "profile.parquet", index=False)
    p = Planner(export)
    r = p.leave_by("s0", "s3", datetime(2026, 12, 23, 13, 10, tzinfo=LOCAL), weekday)
    assert r["schedule"]["headway_minutes"] is not None  # filled from a wider match
    prof["sched_headway_s"] = float("nan")  # no headway anywhere: no comparison, no crash
    prof.to_parquet(export / "profile.parquet", index=False)
    r = Planner(export).leave_by("s0", "s3", datetime(2026, 12, 23, 13, 10, tzinfo=LOCAL), weekday)
    assert r["schedule"]["leave_by"] is None and r["journey_minutes"]["p90"] > 0


def test_planner_rejects_unknown_pairs_and_bad_confidence(model_dir):
    p = Planner(model_dir)
    arrive = datetime(2026, 12, 23, 9, tzinfo=LOCAL)
    with pytest.raises(PlannerError, match="no direct subway trip"):
        p.leave_by("s3", "s0", arrive, weekday)  # wrong direction: not in the data
    with pytest.raises(PlannerError, match="same station"):
        p.leave_by("s1", "s1", arrive, weekday)
    with pytest.raises(PlannerError, match="confidence"):
        p.leave_by("s0", "s3", arrive, weekday, confidence=0.7)
    assert {"line": "Red", "station_id": "s3"} in p.stations("Red")


# ---------- the app without a database ----------
def test_health_and_planner_work_without_database(make_client):
    c = make_client(database_url=None)
    h = c.get("/health").json()
    assert h["database"] is False and h["model_run"] == "test-run" and h["status"] == "degraded"
    r = c.get(
        "/v1/planner/leave-by",
        params={"origin": "s0", "destination": "s2", "arrive_by": "2026-12-24T13:00"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["conditions"]["weather"] == "forecast"
    assert c.get("/v1/routes").status_code == 503  # reliability needs the database
    assert c.get("/openapi.json").json()["info"]["title"] == "TransitIQ API"


def test_planner_errors_map_to_http(make_client):
    c = make_client(database_url=None)
    params = {"origin": "s3", "destination": "s0", "arrive_by": "2026-12-24T13:00"}
    assert c.get("/v1/planner/leave-by", params=params).status_code == 404
    params = {
        "origin": "s0",
        "destination": "s3",
        "arrive_by": "2026-12-24T13:00",
        "confidence": 0.7,
    }
    assert c.get("/v1/planner/leave-by", params=params).status_code == 400


def test_live_proxy_caches_and_reshapes(make_client, upstream):
    c = make_client(database_url=None)
    for _ in range(5):
        r = c.get("/v1/live/predictions", params={"stop": "place-pktrm", "route": "Red"})
        assert r.status_code == 200
    body = r.json()
    assert upstream.calls["/predictions"] == 1  # one upstream call for five requests
    assert body["data"][0]["headsign"] == "Ashmont" and body["stale"] is False
    upstream.fail = True
    assert c.get("/v1/live/vehicles", params={"route": "Red"}).status_code == 502


def test_anonymous_rate_limit(make_client):
    c = make_client(database_url=None, anon_rpm=3)
    codes = [c.get("/v1/live/vehicles", params={"route": "Red"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    r = c.get("/v1/live/vehicles", params={"route": "Red"})
    assert r.headers["Retry-After"] and "rate limit" in r.json()["detail"]
    assert c.get("/health").status_code == 200  # health is never limited


# ---------- the app with Postgres (gold fixture) ----------
def test_reliability_endpoints(make_client, pg_url):
    c = make_client(database_url=pg_url)
    assert [r["route_id"] for r in c.get("/v1/routes", params={"mode": "bus"}).json()] == [
        "32",
        "66",
    ]
    red = c.get("/v1/routes/Red").json()
    assert red["overall"]["on_time_rate"] == pytest.approx((0.9 * 100 + 0.7 * 300) / 400)
    assert [b["bucket_start"] for b in red["by_time_bucket"]] == ["08:00", "08:15"]
    assert c.get("/v1/routes/Nope").status_code == 404
    found = c.get("/v1/stations", params={"q": "park"}).json()
    assert [s["station_id"] for s in found] == ["s1", "s2"]  # platforms excluded
    beta = c.get("/v1/stations/s1").json()
    assert beta["wait_by_time_bucket"][0]["expected_wait_seconds"] == pytest.approx(125)
    assert [o["facility_id"] for o in beta["outages_now"]] == ["f1"]
    lb = c.get("/v1/ghost-trips/leaderboard", params={"mode": "bus"}).json()
    assert [(r["route_id"], r["ghost_trips"], r["judged_trips"]) for r in lb] == [
        ("32", 2, 12),
        ("66", 1, 19),  # the canceled trip is not judged (same rule as the gold mart)
    ]
    assert c.get("/v1/ghost-trips/summary").json()[0]["ghost_trips"] == 3
    bunch = c.get("/v1/bunching/leaderboard", params={"days": 10}).json()
    assert bunch[0]["route_id"] == "32" and sum(b["bunching_events"] for b in bunch) == 11
    assert [o["facility_id"] for o in c.get("/v1/accessibility/outages").json()] == ["f1"]
    recent = c.get("/v1/accessibility/outages", params={"status": "recent"}).json()
    assert {o["facility_id"] for o in recent} == {"f1", "f2"}
    meta = c.get("/v1/meta").json()
    assert (
        meta["gold_tables"][0]["table_name"] == "dim_route" and meta["model"]["run"] == "test-run"
    )


def test_planner_uses_holiday_calendar_and_live_alerts(make_client, pg_url):
    c = make_client(database_url=pg_url)
    params = {"origin": "s0", "destination": "s3", "arrive_by": "2026-12-25T13:00"}
    r = c.get("/v1/planner/leave-by", params=params).json()
    assert r["conditions"]["day_type"] == "holiday"  # from gold.dim_date, not the weekday rule
    assert r["conditions"]["alerts"]["delay_alerts"] == 1
    names = {s["station_id"]: s["name"] for s in c.get("/v1/planner/stations").json()}
    assert names["s1"] == "Beta Park"


def test_api_keys_raise_the_limit_and_bad_keys_are_rejected(make_client, pg_url):
    c = make_client(database_url=pg_url, anon_rpm=1)
    assert c.get("/v1/routes").status_code == 200
    assert c.get("/v1/routes").status_code == 429
    assert c.get("/v1/routes", headers={"X-API-Key": "tiq_nope"}).status_code == 401

    from transitiq_api.security import KeyStore

    store = KeyStore(c.app.state.tiq.db)
    plain, prefix = c.portal.call(store.create, "test", 5)
    r = c.get("/v1/routes", headers={"X-API-Key": plain})
    assert r.status_code == 200 and r.headers["X-RateLimit-Limit"] == "5"


def test_requests_are_logged_for_latency_stats(make_client, pg_url):
    import psycopg

    c = make_client(database_url=pg_url)
    for _ in range(3):
        c.get("/v1/routes")
    c.get("/health")
    c.__exit__(None, None, None)  # shutdown waits for pending log writes
    with psycopg.connect(pg_url) as conn:
        rows = conn.execute(
            "SELECT route, count(*) FROM api.request_log GROUP BY route ORDER BY route"
        ).fetchall()
    logged = dict(rows)
    assert logged.get("/v1/routes", 0) >= 3 and "/health" not in logged


def test_real_train_and_export_load_in_the_planner(tmp_path):
    """transitiq-ml train -> export -> Planner: the formats the pipeline writes and the API
    reads must agree (the model_dir fixture builds its export by hand)."""
    pytest.importorskip("lightgbm")
    from transitiq_pipelines.ml.export import export
    from transitiq_pipelines.ml.train import run_training

    from .conftest import synthetic_journeys

    ds = tmp_path / "ml" / "dataset"
    ds.mkdir(parents=True)
    synthetic_journeys(4000).to_parquet(ds / "month=2026-10.parquet")
    run_training(tmp_path, test_days=5, cal_days=5, valid_days=5, max_rounds=60, use_mlflow=False)
    manifest = export(tmp_path / "ml", tmp_path / "ml" / "export")
    assert manifest["station_pairs"] == 6  # s0..s3, forward only
    p = Planner(tmp_path / "ml" / "export")
    assert p.run == manifest["run"]
    r = p.leave_by("s1", "s3", datetime(2026, 12, 23, 12, tzinfo=LOCAL), weekday)
    assert r["journey_minutes"]["p50"] > 0
    # exporting again replaces the folder in place
    assert export(tmp_path / "ml", tmp_path / "ml" / "export")["run"] == manifest["run"]
