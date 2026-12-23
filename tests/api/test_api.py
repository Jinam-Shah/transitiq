"""TransitIQ API: building blocks, the planner, and every endpoint against a real Postgres."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta

import pytest

pytest.importorskip("fastapi")  # API deps: CI and Docker only, not the Windows dev venv
pytest.importorskip("pandas")

from transitiq_api.cache import TTLCache  # noqa: E402
from transitiq_api.mbta import alert_features, decode_polyline, line_status  # noqa: E402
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
from transitiq_api.trips import (  # noqa: E402
    TRANSFER_MINUTES,
    find_path,
    plan_departing,
    plan_options,
    plan_trip,
)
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


def test_polyline_decoding_matches_googles_example():
    assert decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == [
        [38.5, -120.2],
        [40.7, -120.95],
        [43.252, -126.453],
    ]


def test_line_status_ranks_the_worst_active_alert():
    at = datetime(2026, 12, 24, 12, tzinfo=LOCAL)
    alerts = [
        {
            "effect": "DELAY",
            "severity": 3,
            "routes": ["Red"],
            "header": "Red delays",
            "active_period": [{"start": "2026-12-24T00:00:00-05:00"}],
        },
        {
            "effect": "SHUTTLE",
            "severity": 7,
            "routes": ["Green-E"],
            "header": "E shuttle",
            "active_period": [{"start": "2026-12-24T00:00:00-05:00"}],
        },
        {
            "effect": "STATION_CLOSURE",
            "severity": 7,
            "routes": ["Green-E", "Green-C"],
            "header": "Symphony closed",
            "active_period": [{"start": "2026-01-01T00:00:00-05:00"}],
        },
        {
            "effect": "SUSPENSION",
            "severity": 9,
            "routes": ["Blue"],
            "header": "next week",
            "active_period": [{"start": "2026-12-30T00:00:00-05:00"}],
        },
    ]
    status = {r["route_id"]: r for r in line_status(alerts, at)}
    assert status["Red"]["status"] == "delays" and status["Red"]["headlines"] == ["Red delays"]
    assert status["Green-E"]["status"] == "major"
    assert status["Green-E"]["headlines"] == ["E shuttle", "Symphony closed"]
    assert status["Green-C"]["status"] == "notice"  # a closed station is not a line outage
    assert status["Blue"]["status"] == "normal"  # not active yet
    assert status["Orange"] == {"route_id": "Orange", "status": "normal", "headlines": []}


def _graph(rides):
    from collections import defaultdict

    g = {"rides": defaultdict(list), "lines_at": defaultdict(set)}
    for line, a, b, cost, *direction in rides:
        g["rides"][(a, line)].append((cost, b, direction[0] if direction else 0))
        g["lines_at"][a].add(line)
        g["lines_at"][b].add(line)
    return g


def test_find_path_transfers_and_prefers_direct_rides():
    g = _graph(
        [
            ("Green", "lma", "park", 900),
            ("Green", "lma", "kenmore", 300),
            ("Red", "park", "alewife", 1200),
            ("Red", "davis", "park", 800),
            ("Red", "davis", "harvard", 200),
            ("Red", "harvard", "park", 500),
            ("Green", "heath", "copley", 700),
            ("Green", "copley", "riverside", 1500),
        ]
    )
    assert find_path(g, "lma", "alewife") == [
        ("Green", 0, "lma", "park"),
        ("Red", 0, "park", "alewife"),
    ]
    # davis->harvard->park (700 s + a transfer) loses to the direct ride (800 s)
    assert find_path(g, "davis", "park") == [("Red", 0, "davis", "park")]
    # a change between branches of the same line (E to D) is allowed
    assert [leg[3] for leg in find_path(g, "heath", "riverside")] == ["copley", "riverside"]
    with pytest.raises(PlannerError):
        find_path(g, "park", "lma")  # no ride that way in the graph
    with pytest.raises(PlannerError):
        find_path(g, "lma", "nowhere")


def _conditions(at, line):
    dow, day_type, holiday = calendar_fallback(at.astimezone(LOCAL).date())
    return Conditions(dow, day_type, holiday)


def test_trip_with_a_transfer_chains_the_legs_backwards(model_dir, tmp_path):
    import shutil

    import pandas as pd

    arrive = datetime(2026, 12, 23, 13, 0, tzinfo=LOCAL)
    direct = plan_trip(Planner(model_dir), "s0", "s3", arrive, _conditions, 0.9)
    assert direct["transfers"] == 0 and len(direct["legs"]) == 1
    # a change of train at s1: give s0->s1 a second direction id so it is another train
    d = tmp_path / "export"
    shutil.copytree(model_dir, d)
    prof = pd.read_parquet(d / "profile.parquet")
    other = prof[(prof.origin == "s0") & (prof.destination == "s1")].assign(direction_id=1)
    pd.concat([prof, other]).to_parquet(d / "profile.parquet", index=False)
    p = Planner(d)
    # plan s1->s3 first, then s0->s1 before it
    p._graph = _graph([("Red", "s0", "s1", 100, 1), ("Red", "s1", "s3", 100, 0)])
    r = plan_trip(p, "s0", "s3", arrive, _conditions, 0.9, walk_to_minutes=4)
    first, second = r["legs"]
    assert (first["destination"], second["origin"]) == ("s1", "s1")
    assert second["arrive_by"] == arrive.isoformat(timespec="minutes")
    gap = datetime.fromisoformat(second["board_by"]) - datetime.fromisoformat(first["arrive_by"])
    assert gap == timedelta(minutes=TRANSFER_MINUTES)
    leave = datetime.fromisoformat(r["leave_by"])
    assert datetime.fromisoformat(first["board_by"]) - leave == timedelta(minutes=4)
    assert "at least 90%" in r["summary"] and r["transfers"] == 1


def test_pieces_on_the_same_train_are_one_ride(model_dir):
    """Missing pair s0->s3, known s0->s1 and s1->s3 in the same direction: stay on the train."""
    p = Planner(model_dir)
    p._graph = _graph([("Red", "s0", "s1", 100), ("Red", "s1", "s3", 100)])
    arrive = datetime(2026, 12, 23, 13, 0, tzinfo=LOCAL)
    r = plan_trip(p, "s0", "s3", arrive, _conditions, 0.9)
    (leg,) = r["legs"]
    assert (leg["origin"], leg["destination"], leg["pieced_from"]) == ("s0", "s3", 2)
    assert r["transfers"] == 0
    direct = plan_trip(Planner(model_dir), "s0", "s3", arrive, _conditions, 0.9)
    # two waits instead of one: never less time than the direct ride
    assert leg["journey_minutes"]["p90"] >= direct["legs"][0]["journey_minutes"]["p90"]


def test_graph_keeps_the_direction_most_riders_took(model_dir, tmp_path):
    import shutil

    import pandas as pd
    from transitiq_api.trips import build_graph

    d = tmp_path / "export"
    shutil.copytree(model_dir, d)
    prof = pd.read_parquet(d / "profile.parquet")
    odd = prof[(prof.origin == "s0") & (prof.destination == "s3")].head(1).copy()
    odd["direction_id"], odd["riders"] = 1, 1  # one mislabelled rider
    pd.concat([prof, odd]).to_parquet(d / "profile.parquet", index=False)
    g = build_graph(Planner(d))
    assert {direction for _c, to, direction in g["rides"][("s0", "Red")] if to == "s3"} == {0}


def test_find_path_bans_give_alternatives():
    g = _graph(
        [
            ("Green", "lma", "park", 900),
            ("Green", "lma", "haymarket", 1000),
            ("Red", "park", "alewife", 1200),
            ("Orange", "haymarket", "dtx", 120),
            ("Red", "dtx", "alewife", 1300),
        ]
    )
    best = find_path(g, "lma", "alewife")
    assert [leg[3] for leg in best] == ["park", "alewife"]
    alt = find_path(g, "lma", "alewife", banned_changes=frozenset({"park"}))
    assert [leg[0] for leg in alt] == ["Green", "Orange", "Red"]
    with pytest.raises(PlannerError):
        find_path(g, "lma", "alewife", banned_lines=frozenset({"Green"}))


def test_leave_at_finds_the_earliest_arrival_not_before_you_go(model_dir):
    p = Planner(model_dir)
    go = datetime(2026, 12, 23, 13, 0, tzinfo=LOCAL)
    r = plan_departing(p, "s0", "s3", go, _conditions, 0.9, walk_to_minutes=5)
    leave = datetime.fromisoformat(r["leave_by"])
    assert go <= leave <= go + timedelta(minutes=2)
    assert r["depart_at"] == go.isoformat(timespec="minutes")
    # and it is consistent with planning backwards from that arrival
    back = plan_trip(p, "s0", "s3", datetime.fromisoformat(r["arrive_by"]), _conditions, 0.9, 5)
    assert back["leave_by"] == r["leave_by"]


def test_options_are_ranked_and_labelled(model_dir, tmp_path):
    import shutil

    import pandas as pd

    d = tmp_path / "export"
    shutil.copytree(model_dir, d)
    prof = pd.read_parquet(d / "profile.parquet")
    other = prof[(prof.origin == "s0") & (prof.destination == "s1")].assign(direction_id=1)
    pd.concat([prof, other]).to_parquet(d / "profile.parquet", index=False)
    p = Planner(d)
    # the direct ride, or a change of train at s1
    p._graph = _graph(
        [("Red", "s0", "s3", 300), ("Red", "s0", "s1", 100, 1), ("Red", "s1", "s3", 100)]
    )
    arrive = datetime(2026, 12, 23, 13, 0, tzinfo=LOCAL)
    opts = plan_options(p, "s0", "s3", arrive, _conditions, "arrive", 0.9)
    assert opts[0]["label"] == "Best"
    assert [o["leave_by"] for o in opts] == sorted((o["leave_by"] for o in opts), reverse=True)
    assert len({tuple(leg["origin"] for leg in o["legs"]) for o in opts}) == len(opts)


def test_max_legs_counts_trains_not_pieces():
    from transitiq_api.trips import _rides

    assert _rides([("Red", 0, "a", "b"), ("Red", 0, "b", "c"), ("Green", 1, "c", "d")]) == 2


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
    # soonest first, rows without a time and skipped stops dropped, routes named
    assert [p["trip_id"] for p in body["data"]] == ["t1", "b1", "t2"]
    first, bus = body["data"][0], body["data"][1]
    assert first["route_name"] == "Red Line" and first["direction_name"] == "Ashmont"
    assert bus["route_name"] == "Route 21" and bus["route_kind"] == "bus"
    assert bus["time"] == "2026-12-24T08:05:00-05:00" and bus["direction_name"] == "Ashmont"
    upstream.fail = True
    assert c.get("/v1/live/vehicles", params={"route": "Red"}).status_code == 502


def test_trip_and_sweet_spot_endpoints(make_client):
    c = make_client(database_url=None)
    params = {"origin": "s0", "destination": "s3", "arrive_by": "2026-12-23T09:00"}
    r = c.get("/v1/planner/trip", params=params)
    assert r.status_code == 200, r.text
    assert r.json()["legs"][0]["line"] == "Red" and r.json()["transfers"] == 0
    bad = c.get("/v1/planner/trip", params={**params, "origin": "s3", "destination": "s0"})
    assert bad.status_code == 400
    sweet = {"origin": "s0", "destination": "s3", "day": "2026-12-23"}
    body = c.get("/v1/planner/sweet-spot", params=sweet).json()
    assert len(body["points"]) == 17  # 6:00 to 10:00 every 15 minutes
    allow = {pt["arrive_by"][11:16]: pt["minutes_to_allow"] for pt in body["points"]}
    assert allow["08:30"] > allow["10:00"]  # the synthetic rush (7:30-9) costs time
    assert body["best"]["minutes_to_allow"] == min(allow.values())
    too_many = {**sweet, "start": "05:00", "end": "23:00", "step_minutes": 10}
    assert c.get("/v1/planner/sweet-spot", params=too_many).status_code == 400


def test_trips_endpoint_arrive_or_depart(make_client):
    c = make_client(database_url=None)
    base = {"origin": "s0", "destination": "s3"}
    r = c.get("/v1/planner/trips", params={**base, "arrive_by": "2026-12-23T09:00"})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "arrive" and r.json()["options"][0]["label"] == "Best"
    r = c.get("/v1/planner/trips", params={**base, "depart_at": "2026-12-23T08:00"}).json()
    assert r["mode"] == "depart" and r["options"][0]["leave_by"] >= "2026-12-23T08:00"
    both = {**base, "arrive_by": "2026-12-23T09:00", "depart_at": "2026-12-23T08:00"}
    assert c.get("/v1/planner/trips", params=both).status_code == 400
    assert c.get("/v1/planner/trips", params=base).status_code == 400


def test_network_status_and_accessibility(make_client, upstream):
    c = make_client(database_url=None)
    routes = c.get("/v1/network/routes").json()["data"]
    by_id = {r["route_id"]: r for r in routes}
    assert by_id["742"]["name"] == "SL2" and by_id["742"]["kind"] == "silver_line"
    assert by_id["39"]["name"] == "Route 39" and by_id["39"]["kind"] == "bus"
    assert by_id["Red"]["color"] == "#DA291C"
    buses = c.get("/v1/network/routes", params={"kind": "bus"}).json()["data"]
    assert [r["route_id"] for r in buses] == ["39"]

    net = c.get("/v1/network/routes/Red").json()["data"]
    assert [s["station_id"] for s in net["stations"]] == ["place-pktrm", "place-dwnxg"]
    assert net["patterns"][0]["stops"] == ["place-pktrm", "place-dwnxg"]
    assert net["platforms"]["70075"] == "place-pktrm"
    assert net["patterns"][0]["shape"][0] == [38.5, -120.2]
    c.get("/v1/network/routes/Red")
    assert upstream.calls["/route_patterns"] == 1  # cached for a day
    bus = c.get("/v1/network/routes/39").json()["data"]  # no canonical: most typical only
    assert upstream.calls["/route_patterns"] == 3
    assert [p["pattern_id"] for p in bus["patterns"]] == ["Red-1-0"]
    assert c.get("/v1/network/routes/Nope").status_code == 404
    assert c.get("/v1/network/routes/bad%20id").status_code == 422

    served = c.get("/v1/network/stations/place-asmnl/routes").json()["data"]
    assert {r["route_id"] for r in served} == {"Red", "742", "39"}
    status = {r["route_id"]: r for r in c.get("/v1/live/status").json()["data"]}
    assert status["Red"]["status"] == "delays" and status["Blue"]["status"] == "normal"
    acc = c.get("/v1/live/accessibility", params={"station": "place-pktrm"}).json()["data"]
    assert [a["effect"] for a in acc] == ["ELEVATOR_CLOSURE"]
    none = c.get("/v1/live/accessibility", params={"station": "place-davis"}).json()["data"]
    assert none == []


def test_vehicles_for_several_routes_in_one_call(make_client, upstream):
    c = make_client(database_url=None)
    body = c.get("/v1/live/vehicles", params={"route": "Orange,Red"}).json()
    assert {v["route_id"] for v in body["data"]} == {"Red", "Orange"}
    c.get("/v1/live/vehicles", params={"route": "Red,Orange,Red"})  # same set, cached
    assert upstream.calls["/vehicles"] == 1
    assert c.get("/v1/live/vehicles", params={"route": "Red;DROP"}).status_code == 422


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
