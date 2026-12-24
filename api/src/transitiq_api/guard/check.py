"""Is a saved trip in trouble, and what should the rider do? (D-039)

For a trip whose usual leave-by time is coming up, the MBTA alerts on the routes it uses are
checked for the time it is on the move, and only for the part of each route it rides (a shuttle
between Ashmont and JFK says nothing to someone riding Park Street to Alewife):

    major   no service (suspension, shuttle, cancellation) or a closed stop or detour on the way:
            the trip is re-planned without that route, and the rider gets the new way and time
    delays  trains or buses running late: leave earlier by the delay the alert names (or 10
            minutes) on top of the usual safe leave-by time

Elevator and escalator outages at the stations used are mentioned when a notice is sent, but
do not trigger one on their own (many last for weeks; a daily push would be noise).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from transitiq_api.mbta import DELAY_EFFECTS, MAJOR_EFFECTS, active_now
from transitiq_api.planner import LOCAL, clock

AROUND = {"STATION_CLOSURE", "STOP_CLOSURE", "DETOUR"}  # these need a way around, like MAJOR
WARN_BEFORE = (timedelta(minutes=75), timedelta(minutes=10))  # notify this long before leaving
DEFAULT_DELAY = 10


def next_arrival(arrive_by: str, days: list[int], now: datetime) -> datetime | None:
    """The next arrive-by time on one of the trip's days (ISO weekdays), after `now`."""
    h, m = (int(x) for x in arrive_by.split(":")[:2])
    local = now.astimezone(LOCAL)
    for i in range(8):
        d = local.date() + timedelta(days=i)
        if d.isoweekday() not in days:
            continue
        t = datetime.combine(d, time(h, m), tzinfo=LOCAL)
        if t > now:
            return t
    return None


def delay_minutes(header: str | None) -> int:
    """ "Delays of about 15 minutes" -> 15; "10-20 minutes" -> 20; nothing said -> 10."""
    nums = [int(x) for x in re.findall(r"(\d{1,3})\s*(?:-|to|–)?\s*(?=\d|min)", header or "")]
    nums += [int(x) for x in re.findall(r"(\d{1,3})\s*min", header or "")]
    return max(nums) if nums else DEFAULT_DELAY


def in_quiet_hours(now: datetime, start: int, end: int) -> bool:
    h = now.astimezone(LOCAL).hour
    if start == end:
        return False
    return start <= h or h < end if start > end else start <= h < end


@dataclass
class TripView:
    """What the check needs to know about the planned trip."""

    route_ids: list[str]
    stops: set[str]  # every stop and station the rides pass, board and alight included
    ends: set[str]  # where the rider gets on and off vehicles
    start: datetime
    end: datetime


@dataclass
class Finding:
    level: str  # "major" or "delays"
    alerts: list[dict] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        return ",".join(sorted(a["alert_id"] for a in self.alerts))


def relevant(alerts: list[dict], trip: TripView) -> list[dict]:
    """Alerts active while the trip is under way, on a route it uses, on the part it rides."""
    window = [
        trip.start + timedelta(minutes=m)
        for m in range(0, max(1, int((trip.end - trip.start).total_seconds() // 60)) + 1, 10)
    ]
    out = []
    for a in alerts:
        effect = a.get("effect")
        if effect not in DELAY_EFFECTS | MAJOR_EFFECTS | AROUND:
            continue
        if not set(a.get("routes") or []) & set(trip.route_ids):
            continue
        stops = set(a.get("stops") or [])
        on_my_part = trip.ends if effect in {"STATION_CLOSURE", "STOP_CLOSURE"} else trip.stops
        if stops and not stops & on_my_part:
            continue
        if not any(active_now([a], t) for t in window):
            continue
        out.append(a)
    return out


def assess(alerts: list[dict], trip: TripView) -> Finding | None:
    found = relevant(alerts, trip)
    if not found:
        return None
    major = [a for a in found if a["effect"] in MAJOR_EFFECTS | AROUND]
    pick = major or found
    routes = sorted({r for a in pick for r in a.get("routes") or [] if r in trip.route_ids})
    return Finding("major" if major else "delays", pick, routes)


def message(
    label: str,
    finding: Finding,
    usual_leave: datetime,
    route_names: dict[str, str],
    alternative: dict | None = None,
    access: list[dict] | None = None,
) -> tuple[str, str, datetime | None]:
    """(title, body, new leave-by time) for a notification."""
    names = ", ".join(route_names.get(r, r) for r in finding.routes) or "Your route"
    header = (finding.alerts[0].get("header") or "").strip()
    if len(header) > 160:
        header = header[:157].rstrip() + "..."
    leave: datetime | None
    if finding.level == "delays":
        extra = max(delay_minutes(a.get("header")) for a in finding.alerts)
        leave = usual_leave - timedelta(minutes=extra)
        title = f"{label}: {names} delays"
        advice = f"Leave by {clock(leave)} (usually {clock(usual_leave)})."
    elif alternative is not None:
        leave = datetime.fromisoformat(alternative["reliability"]["safe_depart"])
        title = f"{label}: {names} disrupted"
        way = " → ".join(_ride_name(x) for x in alternative["legs"] if x["kind"] == "ride")
        advice = f"Instead: {way}. Leave by {clock(leave)}."
    else:
        leave = None
        title = f"{label}: {names} disrupted"
        advice = "No good way around it found; allow extra time."
    body = f"{header}\n{advice}" if header else advice
    if access:
        body += "\n" + " ".join(a["header"] for a in access[:2])
    return title, body, leave


def _ride_name(leg: dict) -> str:
    rid = leg["route_id"]
    if rid.startswith("Green-"):
        return f"Green {rid[-1]}"
    if leg.get("route_short"):
        return f"bus {leg['route_short']}" if leg["mode"] == "bus" else leg["route_short"]
    return (leg.get("route_name") or rid).replace(" Line", "")


def upcoming(alerts: list[dict], trip: TripView, now: datetime, days: int = 7) -> list[dict]:
    """Planned disruptions starting in the next `days` on the trip's routes and stops."""
    out = []
    horizon = now + timedelta(days=days)
    for a in alerts:
        if a.get("effect") not in MAJOR_EFFECTS | AROUND:
            continue
        if not set(a.get("routes") or []) & set(trip.route_ids):
            continue
        stops = set(a.get("stops") or [])
        if stops and not stops & trip.stops:
            continue
        for p in a.get("active_period") or []:
            start = datetime.fromisoformat(p["start"]) if p.get("start") else None
            if start and now < start <= horizon:
                out.append({**a, "starts": start})
                break
    return sorted(out, key=lambda a: a["starts"])


def service_date(t: datetime) -> date:
    return t.astimezone(LOCAL).date()
