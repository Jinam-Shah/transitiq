"""Package the current Leave-By Planner model for the API (D-032).

The API never reads the DuckDB warehouse. It needs:

    q50.txt ... q95.txt   the LightGBM boosters of the current run
    meta.json             features, category lists, conformal shifts
    report.json           the run's calibration report (served by /v1/meta)
    profile.parquet       what the schedule says for each station pair, by day type and hour:
                          scheduled ride time, scheduled headway, segments, branches serving
    typical.parquet       how a line usually runs, by direction and hour (the "recent delay"
                          features, used when the trip is not in the next hour)
    pairs.parquet         which Green branches (B, C, D, E) riders of each station pair actually
                          took; the model only knows the trunk "Green", for the planner's labels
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


def pair_routes(df: pd.DataFrame, min_share: float = 0.05) -> pd.DataFrame:
    """Branches serving each pair: those carrying at least `min_share` of its riders (D-035).

    The cut-off drops the odd diverted or mislabelled trip, so Kenmore to Park Street lists
    B, C and D but not a rare E-signed train."""
    keys = ["line", "direction_id", "origin", "destination"]
    if "route_taken" not in df.columns:  # datasets built before D-033 lack it
        return pd.DataFrame(columns=[*keys, "routes"])
    counts = df.groupby([*keys, "route_taken"], observed=True).size().rename("n").reset_index()
    counts = counts[counts["n"] > 0]
    counts["share"] = counts["n"] / counts.groupby(keys, observed=True)["n"].transform("sum")
    kept = counts[counts["share"] >= min_share].sort_values([*keys, "route_taken"])
    out = (
        kept.groupby(keys, observed=True)["route_taken"]
        .agg(lambda s: ",".join(str(x) for x in s))
        .rename("routes")
        .reset_index()
    )
    return out.sort_values(keys).reset_index(drop=True)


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
    pairs = pair_routes(df)
    pairs.to_parquet(tmp / "pairs.parquet", index=False)
    manifest = {
        "run": run,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "profile_rows": len(profile),
        "station_pairs": int(profile[["line", "origin", "destination"]].drop_duplicates().shape[0]),
        "typical_rows": len(typical),
        "pair_route_rows": len(pairs),
    }
    (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2), "utf-8")
    old = out_dir.with_name(out_dir.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if out_dir.exists():
        out_dir.rename(old)
    tmp.rename(out_dir)
    shutil.rmtree(old, ignore_errors=True)
    return manifest
