"""Keeps the MBTA schedule loaded and fresh, in a background thread (D-037).

On start the API uses `gtfs_zip` if given (tests, offline), else downloads the MBTA feed into
`gtfs_dir` when it is missing or more than a day old, rebuilds the compact arrays when the
feed is newer than them, and loads them. Until that finishes (a minute on a laptop) journey
requests get a 503 saying so; requests after a day trigger the next refresh while the old
timetable keeps answering.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path

import httpx
import numpy as np

from transitiq_api.transit.gtfs import Timetable, build
from transitiq_api.transit.raptor import Network

log = logging.getLogger(__name__)
MAX_AGE = 24 * 3600


class TransitData:
    def __init__(self, folder: Path, url: str | None, zip_path: Path | None = None):
        self.folder = folder
        self.url = url
        self.zip_path = zip_path
        self.tt: Timetable | None = None
        self.index: list[dict] = []
        self.net: Network | None = None
        self.error: str | None = None
        self.loaded_at = 0.0
        self._loading = False
        self._lock = threading.Lock()
        self._build = threading.Lock()  # one load at a time, even when asked twice
        self._thread: threading.Thread | None = None

    @property
    def ready(self) -> bool:
        return self.tt is not None

    def ensure(self) -> None:
        """Start a (re)load in the background if none is running and the data is old."""
        with self._lock:
            if self._loading or (self.tt is not None and time.time() - self.loaded_at < MAX_AGE):
                return
            if self.tt is None and self.url is None and self.zip_path is None:
                return
            self._loading = True
            self._thread = threading.Thread(target=self._load, name="gtfs-load", daemon=True)
            self._thread.start()

    def load_now(self) -> None:
        """Load in this thread (or wait for the background load already running)."""
        with self._lock:
            running = self._thread if self._loading else None
            if running is None:
                self._loading = True
        if running is not None:
            running.join()
        else:
            self._load()

    def _load(self) -> None:
        with self._build:
            self._load_locked()

    def _load_locked(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            source = self.zip_path or self.folder / "MBTA_GTFS.zip"
            if self.zip_path is None and (
                not source.exists() or time.time() - source.stat().st_mtime > MAX_AGE
            ):
                tmp = source.with_suffix(".part")
                with httpx.stream("GET", self.url, timeout=120, follow_redirects=True) as r:
                    r.raise_for_status()
                    with tmp.open("wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            f.write(chunk)
                tmp.replace(source)
                log.info("downloaded the MBTA schedule (%d MB)", source.stat().st_size >> 20)
            out = self.folder / "compact"
            npz = out / "timetable.npz"
            if not npz.exists() or npz.stat().st_mtime < source.stat().st_mtime:
                log.info("building the timetable: %s", build(source, out))
            tt = Timetable(out)
            net = Network(tt)
            index = _place_index(tt)
            self.tt, self.net, self.index, self.error = tt, net, index, None
            self.loaded_at = time.time()
            log.info("timetable ready: %d stops, %d trips", len(tt.stop_id), len(tt.trip_id))
        except Exception as exc:  # keep serving the old timetable, if any
            self.error = f"{type(exc).__name__}: {exc}"
            log.exception("timetable load failed")
        finally:
            with self._lock:
                self._loading = False

    def find_stop(self, text: str) -> dict | None:
        """An MBTA station or stop by exact name or id ("Park Street", "place-pktrm")."""
        tt = self.tt
        if tt is None:
            return None
        key = text.strip().lower()
        if key in (k.lower() for k in tt.stop_by_id):
            i = next(v for k, v in tt.stop_by_id.items() if k.lower() == key)
        else:
            hits = [
                i
                for i, n in enumerate(tt.stop_name)
                if n
                and n.lower() == key
                and tt.location_type[i] in (0, 1)
                and tt.stop_lat[i] == tt.stop_lat[i]  # skip entrances without coordinates
            ]
            if not hits:
                return None
            hits.sort(key=lambda i: tt.location_type[i] != 1)  # prefer the station
            i = hits[0]
        lat, lon = float(tt.stop_lat[i]), float(tt.stop_lon[i])
        if lat != lat:  # NaN: an entrance without coordinates
            return None
        return {"label": tt.stop_name[i], "lat": lat, "lon": lon}

    def suggest(self, text: str, limit: int = 8) -> list[dict]:
        """Stations and stops whose name starts with, or has a word starting with, the text.

        One entry per name (a bus stop's two sides share a name), stations first, each with
        the routes that serve it."""
        q = _norm(text)
        if len(q) < 2 or not self.index:
            return []
        alias = NICKNAMES.get(" ".join((text or "").lower().split()))
        if alias:
            q = _norm(alias)
        scored = []
        for e in self.index:
            n = e["key"]
            if n.startswith(q):
                score = 0
            elif f" {q}" in f" {n}":
                score = 1
            elif len(q) >= 4 and q in n:
                score = 2
            else:
                continue
            scored.append((score, e["rank"], e["name"], e))
        scored.sort(key=lambda x: x[:3])
        return [
            {k: e[k] for k in ("name", "kind", "lat", "lon", "routes")} for *_, e in scored[:limit]
        ]


# spellings that mean the same thing, so "mass ave" finds "Massachusetts Avenue"
SAME = {
    "avenue": "ave",
    "street": "st",
    "square": "sq",
    "road": "rd",
    "center": "ctr",
    "centre": "ctr",
    "massachusetts": "mass",
    "station": "sta",
    "saint": "st",
    "mount": "mt",
    "boulevard": "blvd",
    "parkway": "pkwy",
    "place": "pl",
    "highway": "hwy",
    "opposite": "opp",
}
# what people call places, for the names the MBTA uses
NICKNAMES = {
    "lma": "Longwood Medical Area",
    "dtx": "Downtown Crossing",
    "gov center": "Government Center",
    "govt center": "Government Center",
    "mgh": "Charles/MGH",
    "jfk": "JFK/UMass",
    "umass": "JFK/UMass",
    "td garden": "North Station",
    "logan": "Airport",
    "bu": "Boston University East",
    "mfa": "Museum of Fine Arts",
    "neu": "Northeastern University",
    "mit": "Kendall/MIT",
}


def _norm(s: str) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split()
    return " ".join(SAME.get(w, w) for w in words)


KIND_RANK = {"station": 0, "stop": 1}


def _place_index(tt: Timetable) -> list[dict]:
    """Every named station and stop, with the routes serving it (from the whole schedule)."""
    st = tt.st
    trip_of_row = np.repeat(np.arange(len(tt.starts) - 1), np.diff(tt.starts))
    pairs = np.unique(np.stack([st["stop"], tt.trip_route[trip_of_row]], axis=1), axis=0)
    routes_at: dict[int, set[int]] = {}
    temporary = {
        i
        for i, r in enumerate(tt.routes)
        if "shuttle" in f"{r['route_id']} {r['long_name']}".lower()
    }
    for s, r in pairs.tolist():
        if r >= 0 and r not in temporary:  # replacement shuttles come and go
            station = tt.stop_by_id.get(tt.parent[s]) if tt.parent[s] else s
            routes_at.setdefault(station if station is not None else s, set()).add(r)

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

    by_name: dict[str, dict] = {}
    for i, name in enumerate(tt.stop_name):
        lt = tt.location_type[i]
        if not name or lt not in (0, 1) or (lt == 0 and tt.parent[i]):
            continue  # platforms are covered by their station
        rs = routes_at.get(i)
        if not rs or tt.stop_lat[i] != tt.stop_lat[i]:
            continue
        kind = "station" if lt == 1 else "stop"
        key = _norm(name)
        entry = by_name.get(key)
        if entry is None or KIND_RANK[kind] < entry["rank"]:
            entry = {
                "key": key,
                "name": name,
                "kind": kind,
                "rank": KIND_RANK[kind],
                "lat": round(float(tt.stop_lat[i]), 6),
                "lon": round(float(tt.stop_lon[i]), 6),
                "route_ids": set(),
            }
            by_name[key] = {
                **entry,
                "route_ids": entry["route_ids"] | (by_name.get(key) or {}).get("route_ids", set()),
            }
            entry = by_name[key]
        entry["route_ids"] |= rs
    out = []
    for e in by_name.values():
        ordered = sorted(e.pop("route_ids"), key=lambda r: (tt.routes[r]["type"] not in (0, 1), r))
        e["routes"] = list(dict.fromkeys(label(r) for r in ordered))[:8]
        out.append(e)
    return out
