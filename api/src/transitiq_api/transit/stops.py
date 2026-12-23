"""The places a rider can start or end a trip: MBTA stations and stops (D-038).

One entry per station (all its platforms) or per bus stop group: stops with the same name
within GROUP_RADIUS metres, usually the two sides of a street. Same-named stops in different
towns stay separate entries and show their town. Each entry lists the routes that serve it
(replacement shuttles left out) and the boardable stops behind it, which is what the router
starts and ends at.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

from transitiq_api.transit.gtfs import Timetable

GROUP_RADIUS = 300  # metres
WALK_SPEED = 1.3 / 1.25  # straight-line metres per second, as the router walks

# spellings that mean the same thing, so "mass ave" finds "Massachusetts Avenue"
SAME = {
    "avenue": "ave", "street": "st", "square": "sq", "road": "rd", "center": "ctr",
    "centre": "ctr", "massachusetts": "mass", "station": "sta", "saint": "st", "mount": "mt",
    "boulevard": "blvd", "parkway": "pkwy", "place": "pl", "highway": "hwy", "opposite": "opp",
}  # fmt: skip
# what people call places, for the names the MBTA uses
NICKNAMES = {
    "lma": "Longwood Medical Area", "dtx": "Downtown Crossing", "gov center": "Government Center",
    "govt center": "Government Center", "mgh": "Charles/MGH", "jfk": "JFK/UMass",
    "umass": "JFK/UMass", "td garden": "North Station", "logan": "Airport",
    "bu": "Boston University East", "mfa": "Museum of Fine Arts", "neu": "Northeastern University",
    "mit": "Kendall/MIT",
}  # fmt: skip


def norm(s: str) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split()
    return " ".join(SAME.get(w, w) for w in words)


def metres(lat1, lon1, lat2, lon2):
    x = np.radians(np.asarray(lon2) - lon1) * math.cos(math.radians(lat1))
    y = np.radians(np.asarray(lat2) - lat1)
    return 6_371_000 * np.sqrt(x * x + y * y)


@dataclass
class Place:
    id: str
    name: str
    kind: str  # "station" or "stop"
    town: str | None
    lat: float
    lon: float
    routes: list[str]
    stops: list[int] = field(repr=False)  # boardable stop indices
    key: str = field(default="", repr=False)

    def public(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "town": self.town,
            "lat": round(self.lat, 6),
            "lon": round(self.lon, 6),
            "routes": self.routes,
        }


class StopIndex:
    def __init__(self, tt: Timetable):
        self.places: list[Place] = []
        self.by_id: dict[str, Place] = {}
        st = tt.st
        trip_of_row = np.repeat(np.arange(len(tt.starts) - 1), np.diff(tt.starts))
        pairs = np.unique(np.stack([st["stop"], tt.trip_route[trip_of_row]], axis=1), axis=0)
        temporary = {
            i
            for i, r in enumerate(tt.routes)
            if "shuttle" in f"{r['route_id']} {r['long_name']}".lower()
        }
        routes_at: dict[int, set[int]] = {}
        for s, r in pairs.tolist():
            if r >= 0 and r not in temporary:
                routes_at.setdefault(s, set()).add(r)

        def label(r: int) -> str:
            x = tt.routes[r]
            rid = x["route_id"]
            if rid.startswith("Green-"):
                return rid[-1]
            if x["short_name"]:
                return x["short_name"]
            if rid.startswith("CR-"):
                return "CR"
            return (x["long_name"] or rid).replace(" Line", "")

        def labels(rs: set[int]) -> list[str]:
            ordered = sorted(rs, key=lambda r: (tt.routes[r]["type"] not in (0, 1), r))
            return list(dict.fromkeys(label(r) for r in ordered))[:8]

        children: dict[int, list[int]] = {}
        for i, parent in enumerate(tt.parent):
            if parent and tt.location_type[i] == 0:
                pi = tt.stop_by_id.get(parent)
                if pi is not None:
                    children.setdefault(pi, []).append(i)
        ok = lambda i: tt.stop_lat[i] == tt.stop_lat[i]  # noqa: E731  (not NaN)

        # stations: every platform behind them
        for i, kids in children.items():
            if tt.location_type[i] != 1 or not ok(i):
                continue
            board = [k for k in kids if routes_at.get(k)]
            rs = set().union(*(routes_at[k] for k in board)) if board else set()
            if not rs:
                continue
            self._add(
                Place(
                    tt.stop_id[i],
                    tt.stop_name[i],
                    "station",
                    tt.town[i] or None,
                    float(tt.stop_lat[i]),
                    float(tt.stop_lon[i]),
                    labels(rs),
                    board,
                )
            )

        # stops outside stations: grouped by name and distance
        by_name: dict[str, list[int]] = {}
        for i, name in enumerate(tt.stop_name):
            if (
                name and tt.location_type[i] == 0 and not tt.parent[i]
                and ok(i) and routes_at.get(i)
            ):  # fmt: skip
                by_name.setdefault(norm(name), []).append(i)
        for members in by_name.values():
            left = list(members)
            while left:
                seed = left[0]
                d = metres(
                    tt.stop_lat[seed], tt.stop_lon[seed], tt.stop_lat[left], tt.stop_lon[left]
                )
                group = [
                    s for s, dist in zip(left, d.tolist(), strict=True) if dist <= GROUP_RADIUS
                ]
                left = [s for s in left if s not in group]
                rs = set().union(*(routes_at[s] for s in group))
                pid = min(tt.stop_id[s] for s in group)
                self._add(
                    Place(
                        pid,
                        tt.stop_name[seed],
                        "stop",
                        tt.town[seed] or None,
                        float(np.mean(tt.stop_lat[group])),
                        float(np.mean(tt.stop_lon[group])),
                        labels(rs),
                        group,
                    )
                )
                for s in group:  # any of the group's stop ids finds the group
                    self.by_id.setdefault(tt.stop_id[s], self.places[-1])
        # a name used in more than one town gets its town shown
        counts: dict[str, int] = {}
        for p in self.places:
            counts[p.key] = counts.get(p.key, 0) + 1
        self._dupes = {k for k, n in counts.items() if n > 1}
        self._lat = np.array([p.lat for p in self.places])
        self._lon = np.array([p.lon for p in self.places])

    def _add(self, p: Place) -> None:
        p.key = norm(p.name)
        self.places.append(p)
        self.by_id[p.id] = p

    def get(self, place_id: str) -> Place | None:
        return self.by_id.get(place_id)

    def suggest(self, text: str, limit: int = 8) -> list[dict]:
        """Names that start with, or have a word starting with, the text; stations first."""
        q = norm(text)
        if len(q) < 2:
            return []
        alias = NICKNAMES.get(" ".join((text or "").lower().split()))
        if alias:
            q = norm(alias)
        scored = []
        for p in self.places:
            n = p.key
            if n.startswith(q):
                score = 0
            elif f" {q}" in f" {n}":
                score = 1
            elif len(q) >= 4 and q in n:
                score = 2
            else:
                continue
            scored.append((score, p.kind != "station", p.name, p.town or "", p))
        scored.sort(key=lambda x: x[:4])
        return [self._row(p) for *_, p in scored[:limit]]

    def nearby(self, lat: float, lon: float, radius: float = 800, limit: int = 5) -> list[dict]:
        """The closest places within `radius` metres, with walking minutes."""
        d = metres(lat, lon, self._lat, self._lon)
        idx = np.nonzero(d <= radius)[0]
        idx = idx[np.argsort(d[idx])][:limit]
        out = []
        for i in idx.tolist():
            row = self._row(self.places[i])
            row["metres"] = int(d[i])
            row["walk_minutes"] = max(1, math.ceil(d[i] / WALK_SPEED / 60))
            out.append(row)
        return out

    def _row(self, p: Place) -> dict:
        row = p.public()
        row["show_town"] = p.key in self._dupes
        return row
