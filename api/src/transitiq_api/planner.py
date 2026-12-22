"""Leave-By Planner: "leave by 8:12 to arrive by 9:00 on 90% of days like this one" (spec D2).

The model (Phase 7, D-027) predicts quantiles of the platform-to-destination journey (waiting
plus riding) for a rider reaching station O at time t. To arrive by T we need the departure
time t at which t + q(t) = T - walk_from, where q is the chosen quantile. q depends on t (hour,
weather, alerts), so t is found by fixed-point iteration: start from T - q(T), recompute q at
the new t, and stop when it moves less than 15 seconds (two or three steps in practice).

Everything the model needs at prediction time comes from:
    profile.parquet   what the schedule says for the pair, day type and hour
    typical.parquet   how the line usually runs at that hour (the "recent delay" features)
    calendar          day of week, day type and holiday from gold.dim_date
    weather           Open-Meteo forecast for that hour (missing if out of range)
    alerts            MBTA service alerts active then (missing without an API key)
Missing inputs are passed as missing; LightGBM routes them as it learned to (D-032).
"""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from transitiq_pipelines.ml import evaluate as ev
from transitiq_pipelines.ml import model as m

LOCAL = ZoneInfo("America/New_York")
CONFIDENCES = (0.5, 0.8, 0.9, 0.95)


def clock(dt: datetime) -> str:
    """8:12 AM (portable; strftime's %-I does not exist on Windows)."""
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


class PlannerError(Exception):
    """A request the planner cannot answer (unknown pair, bad time). Maps to HTTP 4xx."""


@dataclass
class Conditions:
    """External inputs for one moment; any of them may be None (unknown)."""

    day_of_week: int
    day_type: str
    is_holiday: int
    weather: dict | None = None
    alerts: dict | None = None


ConditionsFn = Callable[[datetime], Conditions]


def calendar_fallback(d: date) -> tuple[int, str, int]:
    """Day of week (ISO), day type, holiday flag when gold.dim_date has no row for the date."""
    dow = d.isoweekday()
    return dow, {6: "saturday", 7: "sunday"}.get(dow, "weekday"), 0


class Planner:
    def __init__(self, model_dir: Path):
        import lightgbm as lgb

        self.dir = Path(model_dir)
        self.meta = json.loads((self.dir / "meta.json").read_text("utf-8"))
        self.manifest = json.loads((self.dir / "manifest.json").read_text("utf-8"))
        self.report = json.loads((self.dir / "report.json").read_text("utf-8"))
        self.quantiles = tuple(self.meta["quantiles"])
        self.models = {
            q: lgb.Booster(model_file=str(self.dir / f"q{round(q * 100)}.txt"))
            for q in self.quantiles
        }
        self.offsets = np.asarray(self.meta["conformal_log_offsets"])
        self.categories = self.meta["categories"]
        self.profile = pd.read_parquet(self.dir / "profile.parquet")
        self.typical = pd.read_parquet(self.dir / "typical.parquet")
        pairs = self.profile.groupby(
            ["line", "direction_id", "origin", "destination"], as_index=False
        )["riders"].sum()
        self._pairs = pairs
        routes_file = self.dir / "pairs.parquet"  # branches per pair (export since D-035)
        self.pair_routes: dict[tuple, list[str]] = {}
        if routes_file.exists():
            for r in pd.read_parquet(routes_file).itertuples():
                key = (r.line, int(r.direction_id), r.origin, r.destination)
                self.pair_routes[key] = [x for x in str(r.routes).split(",") if x]
        self._graph = None
        self._lock = threading.Lock()  # one prediction at a time per booster set

    @property
    def run(self) -> str:
        return self.manifest["run"]

    # ---------- what we can answer ----------
    def stations(self, line: str | None = None) -> list[dict]:
        p = self._pairs if line is None else self._pairs[self._pairs["line"] == line]
        out = {}
        for row in p.itertuples():
            for station in (row.origin, row.destination):
                out.setdefault((row.line, station), 0)
        return [{"line": ln, "station_id": s} for ln, s in sorted(out)]

    def resolve(self, origin: str, destination: str) -> tuple[str, int]:
        if origin == destination:
            raise PlannerError("origin and destination are the same station")
        p = self._pairs[
            (self._pairs["origin"] == origin) & (self._pairs["destination"] == destination)
        ]
        if p.empty:
            raise PlannerError(
                f"no direct subway trip from {origin} to {destination} in the model; "
                "use two stations on the same line (see /v1/planner/stations)"
            )
        best = p.sort_values("riders", ascending=False).iloc[0]
        return str(best["line"]), int(best["direction_id"])

    # ---------- features ----------
    def _schedule(self, line, direction, origin, destination, day_type, hour) -> dict:
        p = self.profile
        rows = p[
            (p["line"] == line)
            & (p["direction_id"] == direction)
            & (p["origin"] == origin)
            & (p["destination"] == destination)
        ]
        if rows.empty:
            raise PlannerError("no schedule information for this pair")
        subsets = (
            rows[(rows["day_type"] == day_type) & (rows["hour"] == hour)],
            rows[rows["hour"] == hour],
            rows[(rows["day_type"] == day_type) & ((rows["hour"] - hour).abs() <= 2)],
            rows,
        )
        out = {}
        # each value from the closest match that has it: the first train of the day has no
        # scheduled headway, for example, so that hour's headway comes from a wider match
        for c in ("sched_ride_s", "sched_headway_s", "segments", "routes_serving"):
            out[c] = math.nan
            for subset in subsets:
                value = subset[c].median()
                if not subset.empty and not math.isnan(value):
                    out[c] = float(value)
                    break
        return out

    def _typical(self, line, direction, hour) -> dict:
        t = self.typical
        rows = t[(t["line"] == line) & (t["direction_id"] == direction) & (t["hour"] == hour)]
        if rows.empty:
            rows = t[(t["line"] == line) & (t["direction_id"] == direction)]
        cols = ["recent_ride_ratio", "recent_headway_ratio", "recent_segments"]
        return {c: float(rows[c].median()) if not rows.empty else math.nan for c in cols}

    def feature_row(
        self, line: str, direction: int, origin: str, destination: str, at: datetime, c: Conditions
    ) -> dict:
        local = at.astimezone(LOCAL)
        hour = local.hour
        weather = c.weather or {}
        alerts = c.alerts or {}
        row = {
            "line": line,
            "origin": origin,
            "destination": destination,
            "day_type": c.day_type,
            "direction_id": direction,
            "hour_local": hour + local.minute / 60.0,
            "day_of_week": c.day_of_week,
            "is_holiday": c.is_holiday,
            **self._schedule(line, direction, origin, destination, c.day_type, hour),
            **self._typical(line, direction, hour),
        }
        for name in (
            "temperature_c",
            "precipitation_mm",
            "snowfall_cm",
            "snow_depth_m",
            "wind_gusts_kmh",
        ):
            row[name] = weather.get(name, math.nan)
        for name in ("delay_alerts", "disruption_alerts", "alert_max_severity"):
            row[name] = alerts.get(name, math.nan)
        return row

    def journey_quantiles(self, rows: list[dict]) -> np.ndarray:
        """n x 4 seconds (p50, p80, p90, p95), calibrated and non-crossing."""
        df = pd.DataFrame(rows)
        with self._lock:
            raw = m.predict(self.models, df, self.categories)
        return ev.apply_offsets(raw, self.offsets)

    # ---------- one leg ----------
    def solve_leg(
        self,
        line: str,
        direction: int,
        origin: str,
        destination: str,
        deadline: datetime,
        conditions: Callable[[datetime, str], Conditions],
        j: int,
    ) -> tuple[datetime, np.ndarray, dict, Conditions]:
        """Latest platform time t with t + q_j(t) = deadline (fixed-point iteration)."""

        def at(t: datetime):
            c = conditions(t, line)
            row = self.feature_row(line, direction, origin, destination, t, c)
            return self.journey_quantiles([row])[0], row, c

        t = deadline
        for _ in range(6):
            q, row, c = at(t)
            new_t = deadline - timedelta(seconds=float(q[j]))
            moved = abs((new_t - t).total_seconds())
            t = new_t
            if moved < 15:
                break
        q, row, c = at(t)
        t = deadline - timedelta(seconds=float(q[j]))  # consistent with the quantiles reported
        return t, q, row, c

    # ---------- the answer ----------
    def leave_by(
        self,
        origin: str,
        destination: str,
        arrive_by: datetime,
        conditions: ConditionsFn,
        confidence: float = 0.9,
        walk_to_minutes: float = 0.0,
        walk_from_minutes: float = 0.0,
    ) -> dict:
        if confidence not in self.quantiles:
            raise PlannerError(f"confidence must be one of {list(self.quantiles)}")
        if arrive_by.tzinfo is None:
            arrive_by = arrive_by.replace(tzinfo=LOCAL)
        line, direction = self.resolve(origin, destination)
        j = self.quantiles.index(confidence)
        deadline = arrive_by - timedelta(minutes=walk_from_minutes)
        t, q, row, c = self.solve_leg(
            line, direction, origin, destination, deadline, lambda at, _line: conditions(at), j
        )
        leave = t - timedelta(minutes=walk_to_minutes)

        ride, headway = row["sched_ride_s"], row["sched_headway_s"]
        base = ev.schedule_baseline(np.array([ride]), np.array([headway]), self.quantiles)[0]
        schedule = {"ride_minutes": None, "headway_minutes": None, "leave_by": None}
        schedule["extra_buffer_minutes"] = None
        if not math.isnan(base[j]):  # the timetable gives both numbers
            sched_leave = (
                deadline - timedelta(seconds=float(base[j])) - timedelta(minutes=walk_to_minutes)
            )
            schedule = {
                "ride_minutes": round(ride / 60, 1),
                "headway_minutes": round(headway / 60, 1),
                "leave_by": sched_leave.astimezone(LOCAL).isoformat(timespec="minutes"),
                "extra_buffer_minutes": round((sched_leave - leave).total_seconds() / 60, 1),
            }
        walks = walk_to_minutes + walk_from_minutes
        minutes = {
            f"p{round(qq * 100)}": round(float(v) / 60, 1)
            for qq, v in zip(self.quantiles, q, strict=True)
        }
        typical = round(minutes["p50"] + walks)
        bad = round(minutes["p95"] + walks)
        local_leave = leave.astimezone(LOCAL)
        local_arrive = arrive_by.astimezone(LOCAL)
        return {
            "line": line,
            "direction_id": direction,
            "origin": origin,
            "destination": destination,
            "arrive_by": local_arrive.isoformat(),
            "confidence": confidence,
            "leave_by": local_leave.isoformat(timespec="minutes"),
            "be_on_platform_by": t.astimezone(LOCAL).isoformat(timespec="minutes"),
            "journey_minutes": minutes,
            "door_to_door_minutes": {"typical": typical, "bad_day": bad},
            "schedule": schedule,
            "conditions": {
                "day_type": c.day_type,
                "weather": "forecast" if c.weather else "unavailable",
                "alerts": c.alerts if c.alerts is not None else "unavailable",
                "recent_delays": "typical for this line and hour",
            },
            "summary": (
                f"Leave by {clock(local_leave)} to arrive by {clock(local_arrive)} on "
                f"{round(confidence * 100)}% of days like this one. Typical trip {typical} min. "
                f"Bad days {bad} min."
            ),
            "model_run": self.run,
        }
