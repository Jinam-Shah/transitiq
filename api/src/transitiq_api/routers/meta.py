"""Health and data freshness."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from transitiq_api import __version__
from transitiq_api.deps import client, state

router = APIRouter()


@router.get("/health", tags=["meta"], summary="Liveness and dependencies (no rate limit)")
async def health(request: Request) -> dict:
    s = state(request)
    db_ok = False
    if s.db is not None:
        try:
            await s.db.fetch_one("SELECT 1 AS ok")
            db_ok = True
        except Exception:  # report, never crash the health check
            db_ok = False
    return {
        "status": "ok" if db_ok and s.planner is not None else "degraded",
        "version": __version__,
        "database": db_ok,
        "model_run": s.planner.run if s.planner else None,
        "mbta_api_key": bool(s.settings.mbta_api_key),
    }


@router.get(
    "/v1/meta",
    tags=["meta"],
    summary="When each gold table was last published, and the model's held-out calibration",
    dependencies=[Depends(client)],
)
async def meta(request: Request) -> dict:
    s = state(request)
    tables = []
    if s.db is not None:
        tables = await s.db.fetch_all(
            "SELECT table_name, rows, published_at FROM ("
            "  SELECT DISTINCT ON (table_name) table_name, rows, published_at"
            "  FROM gold.publish_log ORDER BY table_name, published_at DESC) t "
            "ORDER BY table_name"
        )
    model = None
    if s.planner is not None:
        report = s.planner.report
        model = {
            "run": s.planner.run,
            "exported_at": s.planner.manifest.get("exported_at"),
            "station_pairs": s.planner.manifest.get("station_pairs"),
            "test_days": report["split"]["test"],
            "calibration": {
                k: {
                    "share_of_trips_under_estimate": v["coverage"],
                    "pinball_vs_schedule": v["pinball_improvement"],
                }
                for k, v in report["test"]["calibrated"].items()
            },
        }
    return {"gold_tables": tables, "model": model, "source": "MBTA (massDOT) open data"}
