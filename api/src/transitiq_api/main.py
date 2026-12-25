"""FastAPI application: `uvicorn transitiq_api.main:app` (D-032).

    /health                       liveness (no key, no limit)
    /docs, /openapi.json          interactive OpenAPI docs
    /v1/meta                      data freshness and model calibration
    /v1/routes, /v1/stations, /v1/ghost-trips/*, /v1/bunching/*, /v1/accessibility/*
    /v1/planner/stations, /v1/planner/leave-by, /v1/planner/trip, /v1/planner/trips,
                                  /v1/planner/sweet-spot
    /v1/live/predictions, /v1/live/vehicles, /v1/live/alerts, /v1/live/status,
    /v1/live/accessibility
    /v1/network/routes, /v1/network/routes/{route_id}, /v1/network/stations/{id}/routes
    /v1/journeys, /v1/journeys/best-time, /v1/places/suggest|nearby|lookup   stop to stop (D-038)
    /v1/ask, /v1/ask/status       Ask TransitIQ: questions about the public data (D-040)

Every /v1 endpoint works without a key at a low per-IP rate; an X-API-Key raises the limit.
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from transitiq_api import __version__
from transitiq_api.ask.agent import Agent
from transitiq_api.ask.model import OpenAICompatible
from transitiq_api.ask.readonly import ReadOnlyDatabase
from transitiq_api.ask.service import AskService
from transitiq_api.cache import TTLCache
from transitiq_api.config import Settings
from transitiq_api.db import Database
from transitiq_api.guard.send import Mailer, Pusher
from transitiq_api.mbta import MbtaClient
from transitiq_api.ratelimit import RateLimiter
from transitiq_api.routers import ask, guard, journeys, live, meta, network, planner, reliability
from transitiq_api.security import KeyStore
from transitiq_api.transit.data import TransitData
from transitiq_api.weather import WeatherClient

log = logging.getLogger("transitiq_api")
if not log.handlers:  # our own INFO lines ("timetable ready") alongside uvicorn's
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)


@dataclass
class AppState:
    settings: Settings
    db: Database | None
    keys: KeyStore | None
    limiter: RateLimiter
    cache: TTLCache
    http: httpx.AsyncClient
    mbta: MbtaClient
    weather: WeatherClient
    planner: object | None
    transit: TransitData
    pusher: Pusher
    mailer: Mailer
    ask: AskService
    background: set = field(default_factory=set)


def _load_planner(settings: Settings):
    if not (settings.model_dir / "manifest.json").exists():
        log.warning("no model export in %s; planner endpoints return 503", settings.model_dir)
        return None
    from transitiq_api.planner import Planner

    return Planner(settings.model_dir)


async def _start_ask(
    settings: Settings, http: httpx.AsyncClient, database: Database | None
) -> tuple[AskService, ReadOnlyDatabase | None]:
    """Ask TransitIQ runs only with a model key and a role that passes the read-only check."""

    def off(reason: str, ro: ReadOnlyDatabase | None = None):
        return AskService(None, reason), ro

    if not settings.gemini_api_key:
        return off("GEMINI_API_KEY is not set")
    if not settings.ask_database_url:
        return off("TRANSITIQ_ASK_DATABASE_URL (the read-only role) is not set")
    ro = ReadOnlyDatabase(settings.ask_database_url)
    try:
        safety = await ro.open()
    except Exception as exc:
        log.warning("Ask TransitIQ: cannot connect as the read-only role: %s", exc)
        return off("the read-only database role is not reachable", ro)
    if not safety.ok:
        return off("the database role is not read-only (see the API log)", ro)
    model = OpenAICompatible(
        http, settings.gemini_api_key, settings.ask_model, settings.ask_base_url
    )
    service = AskService(
        Agent(model, ro),
        None,
        per_minute=settings.ask_per_minute,
        per_day=settings.ask_per_day,
        daily_budget=settings.ask_daily_budget,
        db=database,
    )
    return service, ro


def create_app(settings: Settings | None = None, http: httpx.AsyncClient | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        client = http or httpx.AsyncClient(timeout=10.0, headers={"user-agent": "transitiq-api"})
        cache = TTLCache()
        database = Database(settings.database_url) if settings.database_url else None
        if database is not None:
            await database.open()
        ask_service, readonly = await _start_ask(settings, client, database)
        app.state.tiq = AppState(
            settings=settings,
            db=database,
            keys=KeyStore(database) if database else None,
            limiter=RateLimiter(),
            cache=cache,
            http=client,
            mbta=MbtaClient(client, cache, settings.mbta_api_key, settings.mbta_base_url),
            weather=WeatherClient(client, cache, settings.weather_url),
            planner=_load_planner(settings),
            transit=TransitData(settings.gtfs_dir, settings.gtfs_url, settings.gtfs_zip),
            pusher=Pusher(settings.vapid_private_key, settings.vapid_subject),
            mailer=Mailer(
                settings.smtp_host,
                settings.smtp_port,
                settings.smtp_user,
                settings.smtp_password,
                settings.email_from,
            ),  # fmt: skip
            ask=ask_service,
        )
        app.state.tiq.transit.ensure()  # load the MBTA schedule in the background
        try:
            yield
        finally:
            if app.state.tiq.background:
                await asyncio.gather(*app.state.tiq.background, return_exceptions=True)
            if database is not None:
                await database.close()
            if readonly is not None:
                await readonly.close()
            if http is None:
                await client.aclose()

    app = FastAPI(
        title="TransitIQ API",
        version=__version__,
        description=(
            "Boston transit reliability from MBTA data: measured, not scheduled. Aggregates "
            "only; no rider data. Data: MBTA (massDOT) open data; weather: Open-Meteo "
            "(CC BY 4.0)."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET"],
        allow_headers=["X-API-Key"],
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - started) * 1000
        response.headers["Server-Timing"] = f"app;dur={ms:.1f}"
        tiq = getattr(request.app.state, "tiq", None)
        route = request.scope.get("route")
        path = getattr(route, "path", None)
        if tiq and tiq.db is not None and settings.log_requests and path and path != "/health":
            task = asyncio.create_task(
                _log(
                    tiq.db,
                    path,
                    response.status_code,
                    ms,
                    getattr(request.state, "client_id", "anonymous"),
                )
            )
            tiq.background.add(task)
            task.add_done_callback(tiq.background.discard)
        return response

    app.include_router(meta.router)
    app.include_router(reliability.router)
    app.include_router(planner.router)
    app.include_router(live.router)
    app.include_router(network.router)
    app.include_router(journeys.router)
    app.include_router(ask.router)
    app.include_router(guard.router)
    return app


async def _log(db: Database, route: str, status: int, ms: float, client: str) -> None:
    try:
        await db.execute(
            "INSERT INTO api.request_log (route, status, duration_ms, client) "
            "VALUES (%s, %s, %s, %s)",
            (route, status, ms, client),
        )
    except Exception as exc:  # logging must never break a request
        log.debug("request log failed: %s", exc)


app = create_app()
