"""The MBTA schedule (GTFS) as compact arrays, and one service day's timetable (D-037).

`build(zip, out_dir)` reads the feed once and writes `timetable.npz` (stop times as int32
arrays: trip, stop, arrival and departure seconds, pickup and drop-off flags) and
`timetable.json` (stops, routes, trips, calendar). Stop times are read in blocks and their ids
mapped to integers against stops.txt and trips.txt, so the build peaks near 300 MB instead of
the ~750 MB that loading 4.4 million rows as strings takes.

`Timetable.day(date)` gives the trips running that day (plus the previous day's trips that run
past midnight, shifted back 24 hours) grouped into RAPTOR "patterns": trips that stop at the
same stops in the same order, as arrays of arrival and departure times.
"""

from __future__ import annotations

import io
import json
import threading
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pc

GTFS_URL = "https://cdn.mbta.com/MBTA_GTFS.zip"
FORMAT = 2  # bump when build() writes something new; older builds are redone (D-038)
DAY = 86_400
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# route_type: 0 light rail, 1 subway, 2 commuter rail, 3 bus, 4 ferry
MODES = {0: "light_rail", 1: "subway", 2: "commuter_rail", 3: "bus", 4: "ferry"}


def _read(z: zipfile.ZipFile, name: str, cols: list[str]) -> pd.DataFrame:
    if name not in z.namelist():
        return pd.DataFrame(columns=cols)
    present = pc.read_csv(io.BytesIO(z.read(name).splitlines()[0] + b"\n")).column_names
    use = [c for c in cols if c in present]
    table = pc.read_csv(
        io.BytesIO(z.read(name)),
        convert_options=pc.ConvertOptions(
            include_columns=use, column_types={c: pa.string() for c in use}
        ),
    )
    df = table.to_pandas()
    for c in cols:
        if c not in df.columns:
            df[c] = None
    return df[cols]


def _seconds(values: pd.Series) -> np.ndarray:
    """'25:10:00' -> 90600; empty -> -1 (GTFS times may pass 24:00)."""
    s = values.fillna("").astype(str)
    parts = s.str.split(":", expand=True)
    if parts.shape[1] < 3:
        return np.full(len(s), -1, dtype=np.int32)
    h = pd.to_numeric(parts[0], errors="coerce")
    m = pd.to_numeric(parts[1], errors="coerce")
    sec = pd.to_numeric(parts[2], errors="coerce")
    out = (h * 3600 + m * 60 + sec).fillna(-1)
    return out.to_numpy(dtype=np.int32)


def build(zip_path: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    z = zipfile.ZipFile(zip_path)
    stops = _read(
        z,
        "stops.txt",
        [
            "stop_id",
            "stop_name",
            "stop_lat",
            "stop_lon",
            "location_type",
            "parent_station",
            "wheelchair_boarding",
            "platform_name",
            "vehicle_type",
            "municipality",
        ],
    )
    routes = _read(
        z,
        "routes.txt",
        [
            "route_id",
            "route_short_name",
            "route_long_name",
            "route_type",
            "route_color",
            "route_text_color",
            "route_sort_order",
        ],
    )
    trips = _read(
        z, "trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign", "direction_id"]
    )
    calendar = _read(z, "calendar.txt", ["service_id", *WEEKDAYS, "start_date", "end_date"])
    dates = _read(z, "calendar_dates.txt", ["service_id", "date", "exception_type"])
    feed = _read(z, "feed_info.txt", ["feed_version", "feed_start_date", "feed_end_date"])

    stop_index = pd.Index(stops["stop_id"])
    trip_index = pd.Index(trips["trip_id"])
    cols = [
        "trip_id",
        "arrival_time",
        "departure_time",
        "stop_id",
        "stop_sequence",
        "pickup_type",
        "drop_off_type",
    ]
    header = pc.read_csv(io.BytesIO(z.open("stop_times.txt").readline())).column_names
    use = [c for c in cols if c in header]
    reader = pc.open_csv(
        z.open("stop_times.txt"),
        read_options=pc.ReadOptions(block_size=32 << 20),
        convert_options=pc.ConvertOptions(
            include_columns=use, column_types={c: pa.string() for c in use}
        ),
    )
    parts: dict[str, list[np.ndarray]] = {
        k: [] for k in ("trip", "stop", "seq", "arr", "dep", "pick", "drop")
    }
    for batch in reader:
        df = batch.to_pandas()
        parts["trip"].append(trip_index.get_indexer(df["trip_id"]).astype(np.int32))
        parts["stop"].append(stop_index.get_indexer(df["stop_id"]).astype(np.int32))
        parts["seq"].append(pd.to_numeric(df["stop_sequence"]).to_numpy(dtype=np.int32))
        arr, dep = _seconds(df["arrival_time"]), _seconds(df["departure_time"])
        arr = np.where(arr < 0, dep, arr)
        dep = np.where(dep < 0, arr, dep)
        parts["arr"].append(arr)
        parts["dep"].append(dep)
        for key, col in (("pick", "pickup_type"), ("drop", "drop_off_type")):
            v = df[col] if col in df else pd.Series(["0"] * len(df))
            parts[key].append(pd.to_numeric(v, errors="coerce").fillna(0).to_numpy(dtype=np.int8))
        del df
    a = {k: np.concatenate(v) for k, v in parts.items()}
    keep = (a["trip"] >= 0) & (a["stop"] >= 0) & (a["arr"] >= 0)
    a = {k: v[keep] for k, v in a.items()}
    order = np.lexsort((a["seq"], a["trip"]))
    a = {k: v[order] for k, v in a.items()}
    del a["seq"]
    starts = np.searchsorted(a["trip"], np.arange(len(trips) + 1)).astype(np.int64)
    tmp = out_dir / "timetable.tmp.npz"  # written aside, then renamed: never half a file
    np.savez_compressed(tmp, starts=starts, **a)

    def records(df):
        return df.where(df.notna(), None).to_dict("list")

    meta = {
        "format": FORMAT,
        "stops": records(stops),
        "routes": records(routes),
        "trips": records(trips),
        "calendar": records(calendar),
        "calendar_dates": records(dates),
        "feed": records(feed),
    }
    (out_dir / "timetable.tmp.json").write_text(json.dumps(meta), "utf-8")
    (out_dir / "timetable.tmp.json").replace(out_dir / "timetable.json")
    tmp.replace(out_dir / "timetable.npz")  # last: its time stamp says the build finished
    return {
        "stops": len(stops),
        "routes": len(routes),
        "trips": len(trips),
        "stop_times": int(keep.sum()),
    }


@dataclass
class Pattern:
    route: int  # route index
    direction: int
    headsign: str
    stops: np.ndarray  # stop indices in order
    trips: np.ndarray  # trip indices, sorted by first departure
    arr: np.ndarray  # (n_trips, n_stops) seconds since the day's midnight
    dep: np.ndarray
    pick: np.ndarray  # (n_stops,) 1 = no boarding here
    drop: np.ndarray
    _lists: tuple | None = field(default=None, repr=False)
    _cols: list | None = field(default=None, repr=False)

    def lists(self) -> tuple[list[int], list[bool], list[bool]]:
        """Stops and boarding flags as Python lists (the router reads them one at a time)."""
        if self._lists is None:
            self._lists = (self.stops.tolist(), self.pick.tolist(), self.drop.tolist())
        return self._lists

    def column(self, pos: int) -> list[int] | None:
        """Departures at one stop as a sorted list, or None if trips overtake each other there."""
        if self._cols is None:
            self._cols = [None] * self.dep.shape[1]
        col = self._cols[pos]
        if col is None:
            values = self.dep[:, pos]
            col = values.tolist() if bool(np.all(values[1:] >= values[:-1])) else False
            self._cols[pos] = col
        return col or None


@dataclass
class Day:
    date: date
    patterns: list[Pattern]
    # stop -> [(pattern, position)]
    stop_patterns: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    route_ids: list[str] = field(default_factory=list)
    stations: list[str] = field(default_factory=list)  # stop -> parent station (or itself)


class Timetable:
    def __init__(self, folder: Path):
        npz = np.load(folder / "timetable.npz")
        self.starts = npz["starts"]
        self.st = {k: npz[k] for k in ("trip", "stop", "arr", "dep", "pick", "drop")}
        meta = json.loads((folder / "timetable.json").read_text("utf-8"))
        s = meta["stops"]
        self.stop_id = s["stop_id"]
        self.stop_name = s["stop_name"]
        self.stop_lat = np.array([float(x) if x else np.nan for x in s["stop_lat"]])
        self.stop_lon = np.array([float(x) if x else np.nan for x in s["stop_lon"]])
        self.location_type = [int(x or 0) for x in s["location_type"]]
        self.parent = s["parent_station"]
        self.wheelchair = [x == "1" for x in s["wheelchair_boarding"]]
        self.platform = s["platform_name"]
        self.town = s.get("municipality") or [None] * len(self.stop_id)
        self.format = meta.get("format", 1)
        self.stop_by_id = {sid: i for i, sid in enumerate(self.stop_id)}
        r = meta["routes"]
        self.routes = [
            {
                "route_id": r["route_id"][i],
                "short_name": r["route_short_name"][i] or None,
                "long_name": r["route_long_name"][i] or None,
                "type": int(r["route_type"][i] or 3),
                "color": "#" + (r["route_color"][i] or "888888"),
                "text_color": "#" + (r["route_text_color"][i] or "FFFFFF"),
            }
            for i in range(len(r["route_id"]))
        ]
        self.route_by_id = {x["route_id"]: i for i, x in enumerate(self.routes)}
        t = meta["trips"]
        self.trip_id = t["trip_id"]
        self.trip_route = np.array([self.route_by_id.get(x, -1) for x in t["route_id"]])
        self.trip_service = t["service_id"]
        self.trip_headsign = t["trip_headsign"]
        self.trip_direction = [int(x or 0) for x in t["direction_id"]]
        self.calendar = pd.DataFrame(meta["calendar"])
        self.calendar_dates = pd.DataFrame(meta["calendar_dates"])
        self.feed = meta.get("feed") or {}
        self._days: OrderedDict[date, Day] = OrderedDict()
        self._lock = threading.Lock()

    def services(self, d: date) -> set[str]:
        ds = d.strftime("%Y%m%d")
        cal = self.calendar
        on = set()
        if len(cal):
            wd = WEEKDAYS[d.weekday()]
            on = set(
                cal[(cal[wd] == "1") & (cal["start_date"] <= ds) & (cal["end_date"] >= ds)][
                    "service_id"
                ]
            )
        cd = self.calendar_dates
        if len(cd):
            on |= set(cd[(cd["date"] == ds) & (cd["exception_type"] == "1")]["service_id"])
            on -= set(cd[(cd["date"] == ds) & (cd["exception_type"] == "2")]["service_id"])
        return on

    def day(self, d: date) -> Day:
        with self._lock:
            if d in self._days:
                self._days.move_to_end(d)
                return self._days[d]
        built = self._build_day(d)
        with self._lock:
            self._days[d] = built
            while len(self._days) > 3:
                self._days.popitem(last=False)
        return built

    def _build_day(self, d: date) -> Day:
        today, yesterday = self.services(d), self.services(d - timedelta(days=1))
        groups: dict[tuple, list[tuple[int, int]]] = {}
        st = self.st
        for shift, services in ((0, today), (-DAY, yesterday)):
            for trip in range(len(self.trip_id)):
                if self.trip_service[trip] not in services or self.trip_route[trip] < 0:
                    continue
                a, b = self.starts[trip], self.starts[trip + 1]
                if b - a < 2:
                    continue
                if shift and st["dep"][b - 1] < DAY:  # yesterday's trip ended before midnight
                    continue
                key = (
                    int(self.trip_route[trip]),
                    self.trip_direction[trip],
                    st["stop"][a:b].tobytes(),
                )
                groups.setdefault(key, []).append((trip, shift))
        patterns: list[Pattern] = []
        for (route, direction, _), members in groups.items():
            trips = np.array([m[0] for m in members])
            shifts = np.array([m[1] for m in members], dtype=np.int32)
            a0 = self.starts[trips]
            n = int(self.starts[trips[0] + 1] - a0[0])
            idx = a0[:, None] + np.arange(n)[None, :]
            arr = st["arr"][idx] + shifts[:, None]
            dep = st["dep"][idx] + shifts[:, None]
            order = np.argsort(dep[:, 0], kind="stable")
            first = int(a0[0])
            patterns.append(
                Pattern(
                    route=route,
                    direction=direction,
                    headsign=self.trip_headsign[trips[order[0]]] or "",
                    stops=st["stop"][first : first + n].copy(),
                    trips=trips[order],
                    arr=arr[order],
                    dep=dep[order],
                    pick=(st["pick"][first : first + n] == 1),
                    drop=(st["drop"][first : first + n] == 1),
                )
            )
        stop_patterns: dict[int, list[tuple[int, int]]] = {}
        for pi, p in enumerate(patterns):
            for pos, s in enumerate(p.stops.tolist()):
                stop_patterns.setdefault(s, []).append((pi, pos))
        return Day(
            date=d,
            patterns=patterns,
            stop_patterns=stop_patterns,
            route_ids=[r["route_id"] for r in self.routes],
            stations=[self.station_of(i) for i in range(len(self.stop_id))],
        )

    def station_of(self, stop: int) -> str:
        parent = self.parent[stop]
        return parent or self.stop_id[stop]
