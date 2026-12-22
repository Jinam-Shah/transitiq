"""Package the current Leave-By Planner model for the API (D-032).

The API never reads the DuckDB warehouse. It needs:

    q50.txt ... q95.txt   the LightGBM boosters of the current run
    meta.json             features, category lists, conformal shifts
    report.json           the run's calibration report (served by /v1/meta)
    profile.parquet       what the schedule says for each station pair, by day type and hour:
                          scheduled ride time, scheduled headway, segments, branches serving
    typical.parquet       how a line usually runs, by direction and hour (the "recent delay"
                          features, used when the trip is not in the next hour)
    manifest.json         run id, export time, row counts

Both tables come from the training rows (ml/dataset), so the planner only answers for station
pairs the model has seen. The folder is written to a temporary name and renamed into place,
so a running API never reads a half-written export.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from transitiq_pipelines.ml import model as m
from transitiq_pipelines.ml.train import load_dataset

PAIR_KEYS = ["line", "direction_id", "origin", "destination", "day_type", "hour"]
TYPICAL_KEYS = ["line", "direction_id", "hour"]


def schedule_profile(df: pd.DataFrame) -> pd.DataFrame:
    df = df.assign(hour=df["hour_local"].astype(int).clip(0, 23))
    out = (
        df.groupby(PAIR_KEYS, observed=True)
        .agg(
            sched_ride_s=("sched_ride_s", "median"),
            sched_headway_s=("sched_headway_s", "median"),
            segments=("segments", "median"),
            routes_serving=("routes_serving", "median"),
            riders=("journey_s", "size"),
        )
        .reset_index()
    )
    return out.sort_values(PAIR_KEYS).reset_index(drop=True)


def typical_conditions(df: pd.DataFrame) -> pd.DataFrame:
    df = df.assign(hour=df["hour_local"].astype(int).clip(0, 23))
    out = (
        df.groupby(TYPICAL_KEYS, observed=True)
        .agg(
            recent_ride_ratio=("recent_ride_ratio", "median"),
            recent_headway_ratio=("recent_headway_ratio", "median"),
            recent_segments=("recent_segments", "median"),
        )
        .reset_index()
    )
    return out.sort_values(TYPICAL_KEYS).reset_index(drop=True)


def export(ml_dir: Path, out_dir: Path) -> dict:
    current = ml_dir / "models" / "current.json"
    if not current.exists():
        raise FileNotFoundError("no trained model; run `transitiq-ml train` first")
    run = json.loads(current.read_text("utf-8"))["run"]
    run_dir = ml_dir / "models" / run
    df = m.add_derived(load_dataset(ml_dir / "dataset"))

    tmp = out_dir.with_name(out_dir.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for f in sorted(run_dir.glob("q*.txt")) + [run_dir / "meta.json", run_dir / "report.json"]:
        shutil.copy2(f, tmp / f.name)
    profile = schedule_profile(df)
    typical = typical_conditions(df)
    profile.to_parquet(tmp / "profile.parquet", index=False)
    typical.to_parquet(tmp / "typical.parquet", index=False)
    manifest = {
        "run": run,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "profile_rows": len(profile),
        "station_pairs": int(profile[["line", "origin", "destination"]].drop_duplicates().shape[0]),
        "typical_rows": len(typical),
    }
    (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2), "utf-8")
    old = out_dir.with_name(out_dir.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if out_dir.exists():
        out_dir.rename(old)
    tmp.rename(out_dir)
    shutil.rmtree(old, ignore_errors=True)
    return manifest
