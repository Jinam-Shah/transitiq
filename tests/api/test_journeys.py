"""Door-to-door trips (D-037): the schedule, the router, places, and the endpoints."""

from __future__ import annotations

from datetime import date

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("pandas")

from transitiq_api.transit.gtfs import Timetable, build  # noqa: E402
from transitiq_api.transit.journeys import options, options_arriving_by  # noqa: E402
from transitiq_api.transit.places import coords_from_text, in_area, name_from_google  # noqa: E402
from transitiq_api.transit.raptor import Network, search  # noqa: E402

HOME = (42.3000, -71.1000)  # stop A
WORK = (42.3500, -71.0700)  # Downtown D
DAY = date(2026, 12, 29)


@pytest.fixture(scope="module")
def timetable(gtfs_zip, tmp_path_factory):
    out = tmp_path_factory.mktemp("compact")
    counts = build(gtfs_zip, out)
    assert counts["stop_times"] == 96 * 3 + 96 * 2
    return Timetable(out)


def hm(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}"


def test_build_and_one_day(timetable):
    d = timetable.day(DAY)
    assert len(d.patterns) == 2  # bus 1 and the Red Line, one stop order each
    bus = next(p for p in d.patterns if timetable.routes[p.route]["route_id"] == "1")
    assert bus.arr.shape == (96, 3) and hm(int(bus.dep[0, 0])) == "06:00"
    assert timetable.services(DAY) == {"all"}
    assert timetable.station_of(timetable.stop_by_id["C1"]) == "place-c"


def test_router_takes_the_bus_then_the_train(timetable):
    net = Network(timetable)
    (best,) = [j for j in search(net, timetable.day(DAY), HOME, WORK, 8 * 3600) if len(j) > 1]
    rides = [leg for leg in best if leg.kind == "ride"]
    assert [timetable.stop_id[x.from_stop] for x in rides] == ["A", "C1"]
    # bus 8:00 -> C 8:08, a short walk to platform C1, the 8:15 train -> D at 8:25
    assert (hm(rides[0].start), hm(rides[0].end)) == ("08:00", "08:08")
    assert (hm(rides[1].start), hm(rides[1].end)) == ("08:15", "08:25")
    assert any(leg.kind == "walk" and leg.to_stop == timetable.stop_by_id["C1"] for leg in best)


def test_without_the_bus_there_is_no_way(timetable):
    net = Network(timetable)
    bus = timetable.route_by_id["1"]
    # 4 km: too far to walk to the train or all the way
    assert search(net, timetable.day(DAY), HOME, WORK, 8 * 3600, frozenset({bus})) == []


def test_options_and_arrive_by(timetable):
    net = Network(timetable)
    d = timetable.day(DAY)
    found = options(net, d, HOME, WORK, 8 * 3600)
    assert found and hm(found[0][-1].end) == "08:25"
    on_time = options_arriving_by(net, d, HOME, WORK, 9 * 3600)
    first = on_time[0]
    # the 8:30 bus makes the 8:45 train (arrives 8:55); the 8:40 bus would miss it
    assert hm(first[0].start) == "08:30" and first[-1].end <= 9 * 3600


def test_reading_places():
    assert coords_from_text("42.3601, -71.0589") == (42.3601, -71.0589)
    url = "https://www.google.com/maps/place/Fenway+Park/@42.3467,-71.0972,17z/data=!3m1"
    assert coords_from_text(url) == (42.3467, -71.0972)
    assert name_from_google(url) == "Fenway Park"
    pin = "https://www.google.com/maps/place/X/data=!4m6!3m5!1s0x0:0x0!8m2!3d42.35!4d-71.06"
    assert coords_from_text(pin) == (42.35, -71.06)
    assert coords_from_text("https://maps.google.com/?q=42.37,-71.11") == (42.37, -71.11)
    assert coords_from_text("Park Street") is None
    assert in_area(42.36, -71.06) and not in_area(40.71, -74.0)  # Boston yes, New York no


def _ready(c):
    c.app.state.tiq.transit.load_now()


def test_journeys_endpoint(make_client):
    c = make_client(database_url=None)
    _ready(c)
    r = c.get(
        "/v1/journeys",
        params={"from": "42.3000,-71.1000", "to": "Downtown D", "depart_at": "2026-12-29T08:00"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["to"]["source"] == "mbta" and body["from"]["source"] == "coordinates"
    opt = body["options"][0]
    rides = [leg for leg in opt["legs"] if leg["kind"] == "ride"]
    assert [x["mode"] for x in rides] == ["bus", "subway"]
    assert rides[0]["route_short"] == "1" and rides[1]["route_name"] == "Red Line"
    assert rides[1]["from"]["station_id"] == "place-c" and opt["transfers"] == 1
    assert opt["arrive"] == "2026-12-29T08:25-05:00" and len(rides[0]["path"]) == 3
    assert opt["reliability"]["safe_depart"] <= opt["depart"]
    late = c.get(
        "/v1/journeys",
        params={"from": "42.3000,-71.1000", "to": "Downtown D", "arrive_by": "2026-12-29T09:00"},
    )
    assert late.json()["options"][0]["depart"] == "2026-12-29T08:30-05:00"


def test_places_from_addresses_and_links(make_client, upstream):
    c = make_client(database_url=None)
    _ready(c)
    home = c.get("/v1/places/resolve", params={"q": "Home Street"}).json()
    assert home["source"] == "openstreetmap" and home["label"] == "Home Street, Boston"
    assert home["alternatives"][0]["label"] == "Home Street, Quincy"
    c.get("/v1/places/resolve", params={"q": "home street"})
    assert upstream.calls["/search"] == 1  # cached
    assert c.get("/v1/places/resolve", params={"q": "nowhere at all"}).status_code == 404
    short = c.get("/v1/places/resolve", params={"q": "https://maps.app.goo.gl/maps/abc123"}).json()
    assert (short["lat"], short["lon"], short["label"]) == (42.35, -71.07, "Downtown D")
    bad = c.get("/v1/places/resolve", params={"q": "https://evil.example/@42.3,-71.1"})
    assert bad.status_code == 404
    far = c.get("/v1/places/resolve", params={"q": "40.71,-74.00"})
    assert far.status_code == 404 and "outside" in far.json()["detail"]
    st = c.get("/v1/places/resolve", params={"q": "place-d"}).json()
    assert st["source"] == "mbta" and st["label"] == "Downtown D"


def test_journeys_say_when_the_timetable_is_not_loaded(make_client):
    c = make_client(database_url=None, gtfs_zip=None, gtfs_url=None)
    r = c.get("/v1/journeys", params={"from": "42.3,-71.1", "to": "42.35,-71.07"})
    assert r.status_code == 503 and "timetable" in r.json()["detail"]


def test_suggestions_cover_every_stop_with_its_routes(make_client):
    c = make_client(database_url=None)
    _ready(c)
    names = c.get("/v1/places/suggest", params={"q": "central"}).json()["data"]
    assert names == [
        {"name": "Central C", "kind": "station", "lat": 42.3205, "lon": -71.099, "routes": ["Red"]}
    ]
    stops = c.get("/v1/places/suggest", params={"q": "stop"}).json()["data"]
    assert [s["name"] for s in stops] == ["Stop A", "Stop B", "Stop C"]
    assert stops[0]["routes"] == ["1"] and stops[0]["kind"] == "stop"
    assert c.get("/v1/places/suggest", params={"q": "x"}).json()["data"] == []
    # a picked suggestion plans like any place
    r = c.get(
        "/v1/journeys",
        params={"from": "Stop A", "to": "Downtown D", "depart_at": "2026-12-29T08:00"},
    )
    assert r.status_code == 200 and r.json()["from"]["source"] == "mbta"


def test_names_match_the_way_people_write_them():
    from transitiq_api.transit.data import _norm

    assert _norm("Massachusetts Avenue") == _norm("mass ave") == "mass ave"
    assert _norm("Harvard Square") == "harvard sq"
    assert _norm("Kendall/MIT") == "kendall mit"
