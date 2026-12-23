"""Commute Guard runs (D-039): disruption checks every 15 minutes, a weekly email, a test.

`run_checks` looks at every guarded trip whose usual safe leave-by time is 10 to 75 minutes
away, checks the MBTA's alerts against the part of the network it uses, and if something is
wrong sends what to do instead, by push and/or email as the rider chose, outside their quiet
hours, once per trip, day and set of alerts (notification_log). `run_weekly` emails each rider
who asked for it their trips' leave-by times and the closures planned on their routes.
"""

from __future__ import annotations

import html
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode

from starlette.concurrency import run_in_threadpool

from transitiq_api.guard import store
from transitiq_api.guard.check import (
    WARN_BEFORE,
    TripView,
    assess,
    in_quiet_hours,
    message,
    next_arrival,
    service_date,
    upcoming,
)
from transitiq_api.mbta import UpstreamError, active_now
from transitiq_api.planner import LOCAL, clock
from transitiq_api.routers.planner import trip_conditions
from transitiq_api.transit.journeys import Ends, describe, latest, options_arriving_by

log = logging.getLogger(__name__)
LOOK_AHEAD = timedelta(hours=5)  # trips arriving later than this are not planned on this run
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def route_name(r: dict) -> str:
    rid, short = r["route_id"], r["short_name"] or ""
    if rid.startswith("Green-"):
        return f"Green Line {rid[-1]}"
    if r["type"] == 3:
        return short if short.startswith("SL") else f"Bus {short or rid}"
    return r["long_name"] or short or rid


@dataclass
class Planned:
    best: dict  # the described option
    view: TripView
    day: object  # gtfs.Day
    ends: Ends
    arrive: int  # seconds after midnight, at the last stop
    origin: object  # stops.Place
    destination: object


def _describe(s, c: dict, p: Planned, legs, conditions) -> dict:
    return describe(
        s.transit.tt,
        p.day,
        legs,
        p.origin,
        p.destination,
        int(c["walk_to_minutes"]),
        int(c["walk_from_minutes"]),
        s.planner,
        conditions,
        float(c["confidence"]),
    )


def _plan_sync(s, c: dict, when: datetime, conditions) -> Planned | None:
    t = s.transit
    a, b = t.places.get(c["origin"]), t.places.get(c["destination"])
    if a is None or b is None:
        return None
    arrive = when.hour * 3600 + when.minute * 60 - int(c["walk_from_minutes"]) * 60
    d = t.tt.day(when.date())
    ends = Ends.between(t.net, a, b)
    found = options_arriving_by(t.net, d, ends, arrive)
    if not found:
        return None
    legs = found[0]
    p = Planned({}, None, d, ends, arrive, a, b)  # type: ignore[arg-type]
    p.best = _describe(s, c, p, legs, conditions)
    tt = t.tt
    routes, stops, endpoints = [], set(), set()
    for leg in legs:
        if leg.kind != "ride":
            continue
        pat = d.patterns[leg.pattern]
        routes.append(tt.routes[pat.route]["route_id"])
        for x in pat.stops[leg.board_pos : leg.alight_pos + 1].tolist():
            stops |= {tt.stop_id[x], tt.station_of(x)}
        for x in (leg.from_stop, leg.to_stop):
            endpoints |= {tt.stop_id[x], tt.station_of(x)}
    p.view = TripView(
        list(dict.fromkeys(routes)),
        stops,
        endpoints,
        datetime.fromisoformat(p.best["depart"]),
        datetime.fromisoformat(p.best["arrive"]),
    )
    return p


def _around_sync(s, c: dict, p: Planned, routes: list[str], conditions) -> dict | None:
    """The trip re-planned without the disrupted routes, leaving as late as still works."""
    tt = s.transit.tt
    bans = frozenset(tt.route_by_id[r] for r in routes if r in tt.route_by_id)
    found = latest(s.transit.net, p.day, p.ends, p.arrive, bans)
    if not found:
        return None
    return _describe(s, c, p, max(found, key=lambda j: j[0].start), conditions)


def _plan_url(s, c: dict, when: datetime) -> str:
    q = urlencode(
        {
            "from": c["origin"],
            "to": c["destination"],
            "mode": "arrive",
            "day": when.date().isoformat(),
            "time": when.strftime("%H:%M"),
            "walk_to": c["walk_to_minutes"],
            "walk_from": c["walk_from_minutes"],
            "confidence": c["confidence"],
        }
    )
    return f"{s.settings.web_url.rstrip('/')}/plan?{q}"


async def _alerts(s, routes: list[str]) -> list[dict]:
    try:
        found, _ = await s.mbta.alerts(tuple(sorted(routes)))
        return found
    except UpstreamError as exc:
        log.warning("alerts unavailable: %s", exc)
        return []


async def _access(s, stations: set[str], now: datetime) -> list[dict]:
    try:
        found, _ = await s.mbta.access_alerts()
    except UpstreamError:
        return []
    return [a for a in active_now(found, now) if set(a["stops"]) & stations]


async def _log(s, user_id, commute_id, kind, day, fingerprint, channel, status, title, body):
    ok = "sent" if status == "sent" else "failed"
    row = (user_id, commute_id, kind, day, fingerprint, channel, ok, title, body)
    await s.db.execute(store.LOG, row)


async def _push(s, user_id: str, payload: dict) -> str:
    subs = await s.db.fetch_all(store.SUBSCRIPTIONS, (user_id,))
    if not subs:
        return "skipped: no device"
    results = []
    for sub in subs:
        r = await run_in_threadpool(s.pusher.send, sub, payload)
        results.append(r)
        if r == "gone":  # the browser dropped this subscription
            await s.db.execute(store.FORGET_DEVICE, (sub["id"],))
        elif r == "sent":
            await s.db.execute(store.DEVICE_OK, (sub["id"],))
    return "sent" if "sent" in results else results[0]


async def _deliver(s, c: dict, channel: str, note: dict) -> str:
    """Send one notice on one channel and log it."""
    if channel == "push":
        payload = {"title": note["title"], "body": note["body"], "url": note["url"], "tag": c["id"]}
        status = await _push(s, c["user_id"], payload)
    else:
        text = f"{note['body']}\n\nOpen the trip: {note['url']}"
        status = await run_in_threadpool(s.mailer.send, c["email"], note["title"], text, None)
    if not status.startswith("skipped"):
        await _log(s, c["user_id"], c["id"], "disruption", note["day"], note["fingerprint"],
                   channel, status, note["title"], note["body"])  # fmt: skip
    return status


async def _conditions(s, days):
    return await trip_conditions(s, days) if s.planner is not None else None


async def run_checks(s, now: datetime, dry_run: bool = False) -> dict:
    if s.db is None:
        return {"error": "no database"}
    if not s.transit.ready:
        return {"skipped": "timetable loading"}
    await s.db.execute(store.GUARD_SCHEMA)
    trips = await s.db.fetch_all(store.GUARDED_TRIPS)
    today = now.astimezone(LOCAL).date()
    conditions = await _conditions(s, [today + timedelta(days=i) for i in (-1, 0, 1)])
    names = {r["route_id"]: route_name(r) for r in s.transit.tt.routes}
    report: dict = {"trips": len(trips), "checked": 0, "notices": []}
    for c in trips:
        when = next_arrival(c["arrive_by"], c["days"], now)
        if when is None or when - now > LOOK_AHEAD:
            continue
        p = await run_in_threadpool(_plan_sync, s, c, when, conditions)
        if p is None:
            continue
        usual = datetime.fromisoformat(p.best["reliability"]["safe_depart"])
        if not (usual - WARN_BEFORE[0] <= now <= usual - WARN_BEFORE[1]):
            continue
        report["checked"] += 1
        finding = assess(await _alerts(s, p.view.route_ids), p.view)
        if finding is None:
            continue
        alternative = None
        if finding.level == "major":
            alternative = await run_in_threadpool(_around_sync, s, c, p, finding.routes, conditions)
        access = await _access(s, p.view.ends, now)
        title, body, leave = message(c["label"], finding, usual, names, alternative, access)
        note = {
            "trip": c["label"],
            "level": finding.level,
            "title": title,
            "body": body,
            "url": _plan_url(s, c, when),
            "day": service_date(when),
            "fingerprint": finding.fingerprint,
            "leave_by": leave.isoformat(timespec="minutes") if leave else None,
            "sent": {},
        }
        quiet = in_quiet_hours(now, c["quiet_start"], c["quiet_end"])
        channels = (["push"] if c["push_alerts"] else []) + (
            ["email"] if c["email_alerts"] and c["email"] else []
        )
        for channel in channels:
            row = (c["id"], note["day"], note["fingerprint"], channel)
            if quiet:
                status = "skipped: quiet hours"
            elif await s.db.fetch_one(store.ALREADY_SENT, row):
                status = "skipped: already sent"
            elif channel == "push" and not s.pusher.enabled:
                status = "skipped: push not configured (VAPID keys)"
            elif channel == "email" and not s.mailer.enabled:
                status = "skipped: email not configured (SMTP)"
            elif dry_run:
                status = "dry run"
            else:
                status = await _deliver(s, c, channel, note)
            note["sent"][channel] = status
        report["notices"].append({k: v for k, v in note.items() if k not in ("day", "fingerprint")})
    return report


def _when(iso: str) -> str:
    return clock(datetime.fromisoformat(iso))


def _weekly_email(trips: list[dict], web_url: str, token: str | None) -> tuple[str, str, str]:
    lines, cards = [], []
    for t in trips:
        days = ", ".join(DAYS[d - 1] for d in sorted(t["days"]))
        head = f"{t['label']} ({days}, arrive by {t['arrive_by']})"
        best = t.get("best")
        if best:
            way = " → ".join(
                x["route_short"] or x["route_name"] or x["route_id"]
                for x in best["legs"]
                if x["kind"] == "ride"
            )
            safe = _when(best["reliability"]["safe_depart"])
            leave = _when(best["depart"])
            usual = f"Leave by {leave} (to be safe {safe}): {way}, {best['minutes']} min."
        else:
            usual = "No MBTA trip found for its next day."
        notes = [f"{a['starts'].astimezone(LOCAL):%a %b %d}: {a['header']}" for a in t["upcoming"]]
        notes = notes or ["No planned closures on its routes."]
        notes += [f"Accessibility: {a['header']}" for a in t["access"]]
        lines += [head, "  " + usual, *("  - " + x for x in notes), ""]
        items = "".join(f"<li>{html.escape(x)}</li>" for x in notes)
        cards.append(
            f"<h3 style='margin:16px 0 4px'>{html.escape(head)}</h3>"
            f"<p style='margin:0'>{html.escape(usual)}</p><ul>{items}</ul>"
        )
    base = web_url.rstrip("/")
    manage = f"{base}/commutes"
    stop = f"{base}/api/guard/unsubscribe?token={token}" if token else manage
    text = (
        "Your TransitIQ week ahead\n\n"
        + "\n".join(lines)
        + f"\nManage your trips: {manage}\nStop these emails: {stop}\n"
    )
    body = (
        "<div style='font-family:system-ui,sans-serif;max-width:560px'>"
        "<h2>Your TransitIQ week ahead</h2>"
        + "".join(cards)
        + "<p style='color:#64748b;font-size:13px'>"
        f"<a href='{html.escape(manage)}'>Manage your trips</a> · "
        f"<a href='{html.escape(stop)}'>Stop these emails</a></p></div>"
    )
    n = len(trips)
    return f"Your week on the T: {n} saved {'trip' if n == 1 else 'trips'}", text, body


WEEKLY_SENT = (
    "SELECT 1 FROM app.notification_log WHERE user_id = %s AND kind = 'weekly' "
    "AND service_date = %s AND channel = 'email' AND status = 'sent'"
)


async def run_weekly(s, now: datetime, dry_run: bool = False) -> dict:
    if s.db is None:
        return {"error": "no database"}
    if not s.transit.ready:
        return {"skipped": "timetable loading"}
    await s.db.execute(store.GUARD_SCHEMA)
    by_user: dict[str, list[dict]] = defaultdict(list)
    for t in await s.db.fetch_all(store.GUARDED_TRIPS):
        if t["email_weekly"] and t["email"]:
            by_user[t["user_id"]].append(dict(t))
    week = service_date(now)
    today = now.astimezone(LOCAL).date()
    conditions = await _conditions(s, [today + timedelta(days=i) for i in range(-1, 8)])
    report: dict = {"users": len(by_user), "sent": {}}
    for user, items in by_user.items():
        key = user[:6]
        if await s.db.fetch_one(WEEKLY_SENT, (user, week)):
            report["sent"][key] = "skipped: already sent"
            continue
        for t in items:
            t["upcoming"], t["access"] = [], []
            when = next_arrival(t["arrive_by"], t["days"], now)
            p = await run_in_threadpool(_plan_sync, s, t, when, conditions) if when else None
            if p is None:
                continue
            t["best"] = p.best
            t["upcoming"] = upcoming(await _alerts(s, p.view.route_ids), p.view, now)
            t["access"] = await _access(s, p.view.ends, now)
        subject, text, body = _weekly_email(
            items, s.settings.web_url, items[0]["unsubscribe_token"]
        )
        if dry_run or not s.mailer.enabled:
            report["sent"][key] = "dry run" if dry_run else "skipped: email not configured (SMTP)"
            report.setdefault("preview", text)
            continue
        status = await run_in_threadpool(s.mailer.send, items[0]["email"], subject, text, body)
        await _log(s, user, None, "weekly", week, None, "email", status, subject, text[:2000])
        report["sent"][key] = status
    return report


async def send_test(s, user_id: str) -> dict:
    """ "Commute Guard is on": to every device and the email of one rider."""
    if s.db is None:
        return {"error": "no database"}
    await s.db.execute(store.GUARD_SCHEMA)
    row = await s.db.fetch_one(
        "SELECT email FROM app.guard_settings WHERE user_id = %s", (user_id,)
    )
    title = "Commute Guard is on"
    body = "You'll hear from TransitIQ here when a saved trip is disrupted."
    url = f"{s.settings.web_url.rstrip('/')}/commutes"
    out = {}
    if not s.pusher.enabled:
        out["push"] = "skipped: push not configured (VAPID keys)"
    else:
        out["push"] = await _push(
            s, user_id, {"title": title, "body": body, "url": url, "tag": "test"}
        )
        if not out["push"].startswith("skipped"):
            await _log(s, user_id, None, "test", None, None, "push", out["push"], title, body)
    if row and row["email"]:
        if not s.mailer.enabled:
            out["email"] = "skipped: email not configured (SMTP)"
        else:
            out["email"] = await run_in_threadpool(
                s.mailer.send, row["email"], title, f"{body}\n{url}", None
            )
            await _log(s, user_id, None, "test", None, None, "email", out["email"], title, body)
    return out
