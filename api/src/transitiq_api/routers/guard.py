"""Internal Commute Guard endpoints (D-039): for the scheduler and the web app only.

Hidden from the docs and refused (404) unless the caller sends X-Guard-Token equal to
TRANSITIQ_GUARD_TOKEN; with no token configured they do not exist at all.
"""

from __future__ import annotations

import hmac
from datetime import datetime

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from transitiq_api.deps import state
from transitiq_api.guard.runner import run_checks, run_weekly, send_test
from transitiq_api.planner import LOCAL

router = APIRouter(prefix="/internal/guard", include_in_schema=False)


def _check(request: Request, token: str | None) -> None:
    expected = state(request).settings.guard_token
    if not expected or not token or not hmac.compare_digest(expected, token):
        raise HTTPException(404, "Not Found")


def _now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(LOCAL)
    return now if now.tzinfo else now.replace(tzinfo=LOCAL)


@router.post("/run")
async def run(
    request: Request,
    x_guard_token: str | None = Header(None),
    now: datetime | None = Query(None),
    dry_run: bool = Query(False),
) -> dict:
    _check(request, x_guard_token)
    s = state(request)
    s.transit.ensure()
    return await run_checks(s, _now(now), dry_run)


@router.post("/weekly")
async def weekly(
    request: Request,
    x_guard_token: str | None = Header(None),
    now: datetime | None = Query(None),
    dry_run: bool = Query(False),
) -> dict:
    _check(request, x_guard_token)
    s = state(request)
    s.transit.ensure()
    return await run_weekly(s, _now(now), dry_run)


class TestBody(BaseModel):
    user_id: str = Field(min_length=1, max_length=200)


@router.post("/test")
async def test(request: Request, body: TestBody, x_guard_token: str | None = Header(None)) -> dict:
    _check(request, x_guard_token)
    return await send_test(state(request), body.user_id)
