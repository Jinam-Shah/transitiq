"""Trips between MBTA stations and stops (D-037, D-038): schedule, router, places, endpoints."""

from __future__ import annotations

from datetime import date

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("pandas")

from transitiq_api.transit.gtfs import Timetable, build  # noqa: E402
from transitiq_api.transit.journeys import (  # noqa: E402
    Ends,
    best_by_arrival,
    options,
    options_arriving_by,
)
from transitiq_api.transit.raptor import Network, search  # noqa: E402
from transitiq_api.transit.stops import StopIndex, norm  # noqa: E402

DAY = date(2026, 12, 29)


@pytest.fixture(scope="module")
def timetable(gtfs_zip, tmp_path_factory):
    out = tmp_path_factory.mktemp("compact")
    counts = build(gtfs_zip, out)
    assert counts["stop_times"] == 96 * 3 + 96 * 2
    return Timetable(out)


@pytest.fixture(scope="module")
def world(timetable):
    return Network(timetable), StopIndex(timetable)


def hm(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}"


def test_build_and_one_day(timetable):
    d = timetable.day(DAY)
    assert len(d.patterns) == 2  # bus 1 and the Red Line, one stop order each
    bus = next(p for p in d.patterns if timetable.routes[p.route]["route_id"] == "1")
    assert bus.arr.shape == (96, 3) and hm(int(bus.dep[0, 0])) == "06:00"
    assert timetable.services(DAY) == {"all"}
    assert timetable.station_of(timetable.stop_by_id["C1"]) == "place-c"


def test_places_are_stations_and_stop_groups(world):
    _, ix = world
    central = ix.get("place-c")
    assert central.kind == "station" and central.routes == ["Red"] and len(central.stops) == 1
    assert ix.get("A").kind == "stop" and ix.get("A").routes == ["1"]
    assert ix.get("C1") is None  # platforms are reached through their station
    assert [p["id"] for p in ix.suggest("stop")] == ["A", "B", "C"]
    assert ix.suggest("central")[0]["id"] == "place-c"
    near = ix.nearby(42.3001, -71.1001, radius=800)
    assert near[0]["id"] == "A" and near[0]["walk_minutes"] == 1
    assert ix.nearby(42.0, -70.0) == []


def test_router_takes_the_bus_then_the_train(world, timetable):
    net, ix = world
    ends = Ends.between(net, ix.get("A"), ix.get("place-d"))
    (best,) = search(net, timetable.day(DAY), ends.access, ends.egress, 8 * 3600)
    rides = [leg for leg in best if leg.kind == "ride"]
    assert [timetable.stop_id[x.from_stop] for x in rides] == ["A", "C1"]
    # bus 8:00 -> C 8:08, a short walk to platform C1, the 8:15 train -> D at 8:25
    assert (hm(rides[0].start), hm(rides[0].end)) == ("08:00", "08:08")
    assert (hm(rides[1].start), hm(rides[1].end)) == ("08:15", "08:25")
    assert ends.direct_walk is None  # 4 km: too far to suggest walking


def test_without_the_bus_there_is_no_way(world, timetable):
    net, ix = world
    ends = Ends.between(net, ix.get("A"), ix.get("place-d"))
    bus = timetable.route_by_id["1"]
    assert (
        search(net, timetable.day(DAY), ends.access, ends.egress, 8 * 3600, frozenset({bus})) == []
    )


def test_options_arrive_by_and_best_time(world, timetable):
    net, ix = world
    d = timetable.day(DAY)
    ends = Ends.between(net, ix.get("A"), ix.get("place-d"))
    found = options(net, d, ends, 8 * 3600)
    assert found and hm(found[0][-1].end) == "08:25"
    first = options_arriving_by(net, d, ends, 9 * 3600)[0]
    # the 8:30 bus makes the 8:45 train (arrives 8:55); the 8:40 bus would miss it
    assert hm(first[0].start) == "08:30" and first[-1].end <= 9 * 3600
    best = best_by_arrival(net, d, ends, [8 * 3600, 9 * 3600, 5 * 3600])
    assert [hm(j[0].start) if j else None for j in best] == ["07:30", "08:30", None]


def test_close_places_offer_a_walk(world, timetable):
    net, ix = world
    ends = Ends.between(net, ix.get("C"), ix.get("place-c"))  # 150 m apart
    assert ends.direct_walk is not None and ends.direct_walk < 300


def _ready(c):
    c.app.state.tiq.transit.load_now()


def test_journeys_endpoint(make_client):
    c = make_client(database_url=None)
    _ready(c)
    params = {"from": "A", "to": "place-d", "depart_at": "2026-12-29T08:00"}
    r = c.get("/v1/journeys", params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["from"]["name"] == "Stop A" and body["to"]["kind"] == "station"
    opt = body["options"][0]
    rides = [leg for leg in opt["legs"] if leg["kind"] == "ride"]
    assert [x["mode"] for x in rides] == ["bus", "subway"]
    assert rides[0]["route_short"] == "1" and rides[1]["route_name"] == "Red Line"
    assert rides[1]["from"]["station_id"] == "place-c" and opt["transfers"] == 1
    assert opt["depart"] == "2026-12-29T08:00-05:00" and opt["arrive"] == "2026-12-29T08:25-05:00"
    assert opt["reliability"]["safe_depart"] <= opt["depart"]
    # walking 5 min to the stop: leave now at 8:00, at the stop 8:05, so the 8:10 bus
    walk = c.get(
        "/v1/journeys", params={**params, "walk_to_minutes": 5, "walk_from_minutes": 3}
    ).json()
    w = walk["options"][0]
    assert w["legs"][0] == {
        "kind": "walk",
        "depart": "2026-12-29T08:05-05:00",
        "arrive": "2026-12-29T08:10-05:00",
        "minutes": 5,
        "from": {},
        "to": {"name": "Stop A", "place_id": "A", "lat": 42.3, "lon": -71.1},
    }
    assert w["legs"][-1]["minutes"] == 3 and w["arrive"] == "2026-12-29T08:38-05:00"
    late = c.get(
        "/v1/journeys", params={"from": "A", "to": "place-d", "arrive_by": "2026-12-29T09:00"}
    )
    assert late.json()["options"][0]["depart"] == "2026-12-29T08:30-05:00"
    assert c.get("/v1/journeys", params={"from": "A", "to": "nowhere"}).status_code == 404
    assert c.get("/v1/journeys", params={"from": "A", "to": "A"}).status_code == 400


def test_places_endpoints(make_client):
    c = make_client(database_url=None)
    _ready(c)
    s = c.get("/v1/places/suggest", params={"q": "central"}).json()["data"]
    assert s[0]["id"] == "place-c" and s[0]["routes"] == ["Red"]
    assert c.get("/v1/places/suggest", params={"q": "x"}).json()["data"] == []
    near = c.get("/v1/places/nearby", params={"lat": 42.3205, "lon": -71.0990}).json()["data"]
    assert [p["id"] for p in near][:2] == ["place-c", "C"]
    assert c.get("/v1/places/nearby", params={"lat": 40.7, "lon": -74.0}).status_code == 422
    assert c.get("/v1/places/lookup", params={"id": "place-d"}).json()["name"] == "Downtown D"
    assert c.get("/v1/places/lookup", params={"id": "zzz"}).status_code == 404


def test_best_time_endpoint(make_client):
    c = make_client(database_url=None)
    _ready(c)
    p = {"from": "A", "to": "place-d", "day": "2026-12-29", "start": "08:00", "end": "09:00"}
    body = c.get("/v1/journeys/best-time", params=p).json()
    assert [x["arrive_by"][11:16] for x in body["points"]] == [
        "08:00",
        "08:15",
        "08:30",
        "08:45",
        "09:00",
    ]
    assert all(x["minutes_to_allow"] >= 25 for x in body["points"])
    assert body["best"]["minutes_to_allow"] == min(x["minutes_to_allow"] for x in body["points"])


def test_journeys_say_when_the_timetable_is_not_loaded(make_client):
    c = make_client(database_url=None, gtfs_zip=None, gtfs_url=None)
    r = c.get("/v1/journeys", params={"from": "A", "to": "place-d"})
    assert r.status_code == 503 and "timetable" in r.json()["detail"]


def test_names_match_the_way_people_write_them():
    assert norm("Massachusetts Avenue") == norm("mass ave") == "mass ave"
    assert norm("Harvard Square") == "harvard sq"
    assert norm("Kendall/MIT") == "kendall mit"


def test_an_extra_vehicle_on_the_same_trip_is_not_an_option():
    from transitiq_api.transit.journeys import _contains

    assert _contains(("39", "Green", "Red", "350"), ("Green", "Red", "350"))
    assert not _contains(("65", "Orange", "354", "350"), ("Green", "Red", "350"))
    assert not _contains(("Green", "Red"), ("Green", "Red"))  # the same trip is not "more"


def test_walks_in_a_row_are_one_walk():
    from transitiq_api.transit.journeys import _join_walks

    def w(m, to):
        return {"kind": "walk", "depart": "a", "arrive": "b", "minutes": m, "from": {}, "to": to}

    ride = {"kind": "ride"}
    joined = _join_walks([w(5, {"name": "Stop A"}), w(1, {"name": "Station B"}), ride, w(2, {})])
    assert [x["kind"] for x in joined] == ["walk", "ride", "walk"]
    assert joined[0]["minutes"] == 6 and joined[0]["to"] == {"name": "Station B"}
