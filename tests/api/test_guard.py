"""Commute Guard (D-039): the decision logic, the senders, and the runs against Postgres."""

from __future__ import annotations

import base64
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("pandas")

from transitiq_api.guard import check  # noqa: E402
from transitiq_api.guard.check import TripView  # noqa: E402
from transitiq_api.guard.send import Mailer, Pusher  # noqa: E402
from transitiq_api.planner import LOCAL  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def at(hm: str, day: str = "2026-12-29") -> datetime:  # a Tuesday
    return datetime.fromisoformat(f"{day}T{hm}").replace(tzinfo=LOCAL)


def alert(aid, effect, routes, stops=(), header="", start="2026-01-01T00:00:00-05:00", end=None):
    return {
        "alert_id": aid,
        "effect": effect,
        "header": header,
        "routes": list(routes),
        "stops": list(stops),
        "active_period": [{"start": start, "end": end}],
    }


TRIP = TripView(
    route_ids=["Green-E", "Red"],
    stops={"place-lngmd", "place-pktrm", "place-chmnl", "place-alfcl", "70061"},
    ends={"place-lngmd", "place-pktrm", "place-alfcl"},
    start=at("08:00"),
    end=at("08:45"),
)


# ---------- deciding ----------
def test_next_arrival_and_quiet_hours():
    assert check.next_arrival("09:00", [1, 2, 3, 4, 5], at("07:00")) == at("09:00")
    assert check.next_arrival("09:00", [1, 2, 3, 4, 5], at("09:30")) == at("09:00", "2026-12-30")
    assert check.next_arrival("09:00", [6], at("07:00")) == at("09:00", "2027-01-02")
    assert check.in_quiet_hours(at("23:30"), 22, 6) and check.in_quiet_hours(at("05:59"), 22, 6)
    assert not check.in_quiet_hours(at("07:00"), 22, 6)
    assert check.in_quiet_hours(at("13:00"), 12, 14) and not check.in_quiet_hours(at("13:00"), 0, 0)


def test_delay_minutes_from_the_alert_text():
    assert check.delay_minutes("Red Line: Delays of about 15 minutes due to a signal problem") == 15
    assert check.delay_minutes("Delays of 10-20 minutes") == 20
    assert check.delay_minutes("Delays up to 25 min") == 25
    assert check.delay_minutes("Red Line delays") == check.DEFAULT_DELAY


def test_only_alerts_on_the_part_of_the_trip_ridden_count():
    elsewhere = alert("1", "SHUTTLE", ["Red"], ["place-asmnl", "place-shmnl"])  # Ashmont branch
    mine = alert("2", "DELAY", ["Red"], header="Red Line delays of about 15 minutes")
    other_line = alert("3", "SUSPENSION", ["Orange"])
    passing = alert("4", "STATION_CLOSURE", ["Red"], ["place-chmnl"])  # trains skip it: fine
    later = alert("5", "SUSPENSION", ["Red"], start="2026-12-30T00:00:00-05:00")
    assert check.relevant([elsewhere, mine, other_line, passing, later], TRIP) == [mine]
    f = check.assess([elsewhere, mine], TRIP)
    assert f.level == "delays" and f.routes == ["Red"] and f.fingerprint == "2"


def test_no_service_on_my_part_is_major():
    shuttle = alert(
        "9", "SHUTTLE", ["Green-E"], ["place-lngmd", "place-mfa"], header="Shuttle buses"
    )
    closed = alert("8", "STATION_CLOSURE", ["Red"], ["place-alfcl"])
    f = check.assess([shuttle, closed, alert("2", "DELAY", ["Red"])], TRIP)
    assert f.level == "major" and f.routes == ["Green-E", "Red"] and f.fingerprint == "8,9"


def test_messages_say_what_to_do():
    names = {"Red": "Red Line", "Green-E": "Green Line E"}
    delay = check.Finding(
        "delays", [alert("2", "DELAY", ["Red"], header="Delays of about 15 minutes")], ["Red"]
    )
    title, body, leave = check.message("Work", delay, at("08:00"), names)
    assert title == "Work: Red Line delays" and leave == at("07:45")
    assert "Leave by 7:45 AM (usually 8:00 AM)." in body
    major = check.Finding(
        "major", [alert("9", "SHUTTLE", ["Green-E"], header="Shuttle buses")], ["Green-E"]
    )
    alt = {
        "reliability": {"safe_depart": "2026-12-29T07:52-05:00"},
        "legs": [
            {
                "kind": "ride",
                "route_id": "39",
                "route_short": "39",
                "route_name": None,
                "mode": "bus",
            },
            {
                "kind": "ride",
                "route_id": "Orange",
                "route_short": None,
                "route_name": "Orange Line",
                "mode": "subway",
            },
        ],
    }
    title, body, leave = check.message(
        "Work", major, at("08:00"), names, alt, [{"header": "Elevator out"}]
    )
    assert title == "Work: Green Line E disrupted" and leave == at("07:52")
    assert "Instead: bus 39 → Orange. Leave by 7:52 AM." in body and body.endswith("Elevator out")
    assert check.message("Work", major, at("08:00"), names)[2] is None


def test_upcoming_closures_for_the_weekly_email():
    soon = alert(
        "7", "SUSPENSION", ["Red"], start="2027-01-02T05:00:00-05:00", header="Red Line suspended"
    )
    far = alert("6", "SUSPENSION", ["Red"], start="2027-02-01T05:00:00-05:00")
    now_on = alert("5", "SHUTTLE", ["Red"])
    got = check.upcoming([far, soon, now_on], TRIP, at("18:00", "2026-12-27"))
    assert [a["alert_id"] for a in got] == ["7"]


# ---------- sending ----------
def _push_server(status: int):
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update({k.lower(): v for k, v in self.headers.items()})
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(status)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def _subscription(port: int) -> dict:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    raw = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return {
        "endpoint": f"http://127.0.0.1:{port}/p",
        "p256dh": b64(raw),
        "auth": b64(b"0123456789abcdef"),
    }


def test_push_is_signed_encrypted_and_reports_gone_devices():
    pytest.importorskip("pywebpush")
    from transitiq_api.cli import vapid_keys

    public, private = vapid_keys()
    assert len(base64.urlsafe_b64decode(public + "==")) == 65 and len(private) == 43
    pusher = Pusher(private, "mailto:test@example.com")
    srv, seen = _push_server(201)
    try:
        assert pusher.send(_subscription(srv.server_port), {"title": "t", "body": "b"}) == "sent"
    finally:
        srv.shutdown()
    assert seen["authorization"].startswith("vapid t=") and seen["content-encoding"] == "aes128gcm"
    assert seen["ttl"] == "3600"
    srv, _ = _push_server(410)
    try:
        assert pusher.send(_subscription(srv.server_port), {"title": "t"}) == "gone"
    finally:
        srv.shutdown()
    assert not Pusher(None, "mailto:x@y").enabled


def test_email_goes_over_starttls_with_the_app_password(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["server"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            sent["tls"] = True

        def login(self, user, password):
            sent["login"] = (user, password)

        def send_message(self, msg):
            sent["msg"] = msg

    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    m = Mailer("smtp.gmail.com", 587, "me@gmail.com", "abcdabcdabcdabcd", None)
    assert m.send("me@gmail.com", "Hi", "text", "<b>html</b>") == "sent"
    assert sent["server"] == ("smtp.gmail.com", 587) and sent["tls"]
    assert sent["login"] == ("me@gmail.com", "abcdabcdabcdabcd")
    assert sent["msg"]["From"] == "TransitIQ <me@gmail.com>" and sent["msg"].is_multipart()
    assert not Mailer("smtp.gmail.com", 587, None, None, None).enabled


def test_web_and_api_create_the_same_guard_tables():
    from transitiq_api.guard.store import GUARD_SCHEMA

    web = (ROOT / "web/src/lib/db.ts").read_text()

    def tables(sql):
        return {
            m.group(1): set(re.findall(r"^\s+(\w+) \w", m.group(2), re.M))
            for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (app\.\w+) \((.*?)\n\);", sql, re.S)
        }

    api = tables(GUARD_SCHEMA)
    assert set(api) == {"app.guard_settings", "app.push_subscriptions", "app.notification_log"}
    for name, cols in api.items():
        assert tables(web).get(name) == cols, name
    assert "ADD COLUMN IF NOT EXISTS guard boolean" in web


# ---------- runs, against Postgres ----------
COMMUTES = """
CREATE SCHEMA IF NOT EXISTS app;
CREATE TABLE IF NOT EXISTS app.commutes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id text NOT NULL, label text NOT NULL,
    origin text NOT NULL, destination text NOT NULL, arrive_by time NOT NULL,
    days smallint[] NOT NULL, walk_to_minutes smallint NOT NULL DEFAULT 0,
    walk_from_minutes smallint NOT NULL DEFAULT 0, confidence real NOT NULL DEFAULT 0.9,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""


class FakePusher:
    enabled = True

    def __init__(self):
        self.sent = []

    def send(self, sub, payload):
        self.sent.append((sub["endpoint"], payload))
        return "sent"


class FakeMailer:
    enabled = True

    def __init__(self):
        self.sent = []

    def send(self, to, subject, text, html=None):
        self.sent.append((to, subject, text, html))
        return "sent"


@pytest.fixture
def guard(make_client, pg_url, upstream):
    import psycopg

    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute(COMMUTES)
        conn.execute("TRUNCATE app.commutes")
        for t in ("app.guard_settings", "app.push_subscriptions", "app.notification_log"):
            conn.execute(f"DROP TABLE IF EXISTS {t}")
    c = make_client(database_url=pg_url, guard_token="secret-token")
    c.app.state.tiq.transit.load_now()
    c.app.state.tiq.pusher, c.app.state.tiq.mailer = FakePusher(), FakeMailer()

    def sql(q, params=None):
        with psycopg.connect(pg_url, autocommit=True) as conn:
            cur = conn.execute(q, params)
            return cur.fetchall() if cur.description else None

    def run(path="run", **params):
        r = c.post(
            f"/internal/guard/{path}", params=params, headers={"X-Guard-Token": "secret-token"}
        )
        assert r.status_code == 200, r.text
        return r.json()

    run(now="2026-12-29T03:00", dry_run=True)  # creates the guard tables
    upstream.extra_alerts.clear()
    return c, sql, run, upstream


def _trip(sql, label="Work", to="C", arrive="09:00"):
    sql(
        "INSERT INTO app.commutes (user_id, label, origin, destination, arrive_by, days) "
        "VALUES ('github:1', %s, 'A', %s, %s, '{1,2,3,4,5,6,7}') RETURNING id",
        (label, to, arrive),
    )
    sql(
        "INSERT INTO app.push_subscriptions (user_id, endpoint, p256dh, auth) "
        "VALUES ('github:1', 'https://push.test/1', 'k', 'a') ON CONFLICT DO NOTHING"
    )


def _bus_alert(effect, header):
    return {
        "id": f"bus-{effect}",
        "attributes": {
            "effect": effect,
            "severity": 7,
            "header": header,
            "active_period": [{"start": "2026-12-01T00:00:00-05:00"}],
            "informed_entity": [{"route": "1", "route_type": 3}],
        },
    }


def test_internal_endpoints_need_the_token(make_client):
    c = make_client(database_url=None, guard_token="secret-token")
    assert c.post("/internal/guard/run").status_code == 404
    assert c.post("/internal/guard/run", headers={"X-Guard-Token": "nope"}).status_code == 404
    off = make_client(database_url=None)
    assert off.post("/internal/guard/run", headers={"X-Guard-Token": ""}).status_code == 404
    assert "/internal/guard/run" not in c.get("/openapi.json").text


def test_a_quiet_morning_sends_nothing(guard):
    c, sql, run, _ = guard
    _trip(sql)  # bus 1 from A to C: arrive 9:00 -> leave about 8:40
    report = run(now="2026-12-29T07:50")
    assert report["checked"] == 1 and report["notices"] == []
    assert run(now="2026-12-29T05:00")["checked"] == 0  # too early to look


def test_delays_on_my_bus_push_once(guard):
    c, sql, run, upstream = guard
    _trip(sql)
    upstream.extra_alerts.append(_bus_alert("DELAY", "Route 1: delays of about 20 minutes"))
    report = run(now="2026-12-29T07:50")
    (notice,) = report["notices"]
    assert notice["title"] == "Work: Bus 1 delays" and notice["sent"] == {"push": "sent"}
    # the 8:50 bus is the last to reach C by 9:00; 20 minutes of delay: leave at 8:30
    assert "Leave by 8:30 AM (usually 8:50 AM)." in notice["body"]
    assert notice["leave_by"] == "2026-12-29T08:30-05:00"
    ((endpoint, payload),) = c.app.state.tiq.pusher.sent
    assert endpoint == "https://push.test/1" and payload["url"].startswith(
        "http://localhost:3000/plan?from=A&to=C"
    )
    again = run(now="2026-12-29T08:05")
    assert again["notices"][0]["sent"] == {"push": "skipped: already sent"}
    assert len(c.app.state.tiq.pusher.sent) == 1
    logged = sql("SELECT kind, channel, status FROM app.notification_log")
    assert logged == [("disruption", "push", "sent")]


def test_email_alerts_and_quiet_hours_follow_the_settings(guard):
    c, sql, run, upstream = guard
    _trip(sql)
    upstream.extra_alerts.append(_bus_alert("SUSPENSION", "Route 1 suspended"))
    sql(
        "INSERT INTO app.guard_settings (user_id, email, email_alerts, push_alerts, quiet_start, "
        "quiet_end) VALUES ('github:1', 'me@example.com', true, false, 7, 8)"
    )
    quiet = run(now="2026-12-29T07:50")["notices"][0]
    assert quiet["sent"] == {"email": "skipped: quiet hours"} and quiet["level"] == "major"
    assert "No good way around it" in quiet["body"]  # nothing else runs from A
    sql("UPDATE app.guard_settings SET quiet_start = 22, quiet_end = 6")
    assert run(now="2026-12-29T07:55")["notices"][0]["sent"] == {"email": "sent"}
    ((to, subject, text, _),) = c.app.state.tiq.mailer.sent
    assert (
        to == "me@example.com" and subject == "Work: Bus 1 disrupted" and "Open the trip:" in text
    )


def test_guard_off_for_a_trip_and_dry_runs(guard):
    c, sql, run, upstream = guard
    _trip(sql)
    upstream.extra_alerts.append(_bus_alert("DELAY", "Route 1 delays"))
    assert run(now="2026-12-29T07:50", dry_run=True)["notices"][0]["sent"] == {"push": "dry run"}
    assert c.app.state.tiq.pusher.sent == []
    sql("UPDATE app.commutes SET guard = false")
    assert run(now="2026-12-29T07:50")["trips"] == 0


def test_weekly_email_once_with_upcoming_closures(guard):
    c, sql, run, upstream = guard
    _trip(sql, label="Temple", to="place-d")
    sql(
        "INSERT INTO app.guard_settings (user_id, email, email_weekly) "
        "VALUES ('github:1', 'me@example.com', true)"
    )
    upstream.extra_alerts.append(
        {
            "id": "red-weekend",
            "attributes": {
                "effect": "SHUTTLE",
                "severity": 7,
                "header": "Red Line shuttle buses this weekend",
                "active_period": [{"start": "2027-01-02T05:00:00-05:00"}],
                "informed_entity": [{"route": "Red", "route_type": 1}],
            },
        }
    )
    report = run("weekly", now="2026-12-27T18:00")
    assert list(report["sent"].values()) == ["sent"]
    ((to, subject, text, html),) = c.app.state.tiq.mailer.sent
    assert subject == "Your week on the T: 1 saved trip"
    assert "Temple (Mon, Tue, Wed, Thu, Fri, Sat, Sun, arrive by 09:00)" in text
    assert "Red Line shuttle buses this weekend" in text and "Stop these emails:" in text
    assert "/api/guard/unsubscribe?token=" in html
    assert list(run("weekly", now="2026-12-27T18:30")["sent"].values()) == ["skipped: already sent"]


def test_test_notification(guard):
    c, sql, run, _ = guard
    _trip(sql)
    r = c.post(
        "/internal/guard/test",
        json={"user_id": "github:1"},
        headers={"X-Guard-Token": "secret-token"},
    )
    assert r.json() == {"push": "sent"}
    assert c.app.state.tiq.pusher.sent[0][1]["title"] == "Commute Guard is on"
