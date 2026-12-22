"""Check the API against the synthetic sample's real published gold tables (CI).

tests/api use a hand-written gold fixture; this runs the same endpoints against what
`transitiq-gold publish` actually wrote for the sample, so a column renamed in dbt or in the
publisher breaks CI here instead of in production. Known answers come from the sample
(transitiq_pipelines/silver/sample.py): route SB1 has 5 judged trips, 1 ghost.

    TRANSITIQ_API_DATABASE_URL=postgresql://... python scripts/check_api_sample.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from transitiq_api.config import Settings
from transitiq_api.main import create_app


def main() -> int:
    settings = Settings(
        database_url=os.environ.get("TRANSITIQ_API_DATABASE_URL") or os.environ["TRANSITIQ_PG_URL"],
        model_dir=Path(
            "no-model"
        ),  # the sample is too small to train on; planner is tested elsewhere
        log_requests=False,
    )
    failures = []

    def expect(label, actual, expected):
        ok = actual == expected
        print(
            f"[{'PASS' if ok else 'FAIL'}] {label}: {actual!r}"
            + ("" if ok else f" != {expected!r}")
        )
        if not ok:
            failures.append(label)

    with TestClient(create_app(settings)) as c:
        for path in (
            "/v1/meta",
            "/v1/routes",
            "/v1/routes/Red",
            "/v1/stations?q=Station",
            "/v1/stations/place-davis",
            "/v1/ghost-trips/summary",
            "/v1/bunching/leaderboard?mode=subway",
            "/v1/accessibility/outages?status=recent",
        ):
            expect(f"GET {path}", c.get(path).status_code, 200)
        lb = c.get("/v1/ghost-trips/leaderboard?min_judged=1").json()
        expect(
            "ghost leaderboard SB1",
            [(r["route_id"], r["judged_trips"], r["ghost_trips"]) for r in lb],
            [("SB1", 5, 1)],
        )
        red = c.get("/v1/routes/Red").json()
        expect("Red has an on-time rate", red["overall"]["on_time_rate"] is not None, True)
        expect("planner without a model", c.get("/v1/planner/stations").status_code, 503)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
