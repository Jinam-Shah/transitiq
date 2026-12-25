"""Settings from environment variables (12-factor; no secrets in the repo)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    # Postgres holding the published gold tables (local Docker or Neon) plus the `api` schema
    database_url: str | None
    # folder written by `transitiq-ml export` (model files + schedule profile)
    model_dir: Path
    mbta_api_key: str | None = None
    # requests per minute; keyed clients get their own limit stored with the key
    anon_rate_per_minute: int = 30
    default_key_rate_per_minute: int = 300
    log_requests: bool = True
    mbta_base_url: str = "https://api-v3.mbta.com"
    weather_url: str = "https://api.open-meteo.com/v1/forecast"
    cors_origins: tuple[str, ...] = ("http://localhost:3000",)
    # trips on the whole network (D-037, D-038): the MBTA schedule
    gtfs_dir: Path = Path("data/gtfs")
    gtfs_url: str | None = "https://cdn.mbta.com/MBTA_GTFS.zip"
    gtfs_zip: Path | None = None
    # Commute Guard (D-039): shared secret for the scheduler and web app, push and email
    guard_token: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str = "mailto:transitiq@localhost"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    email_from: str | None = None
    web_url: str = "http://localhost:3000"
    # Ask TransitIQ (D-040): Gemini via its OpenAI-compatible endpoint, a read-only role
    gemini_api_key: str | None = None
    ask_model: str = "gemini-3.5-flash-lite"
    ask_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    ask_database_url: str | None = None
    ask_per_minute: int = 3
    ask_per_day: int = 20
    ask_daily_budget: int = 150

    @classmethod
    def from_env(cls) -> Settings:
        cors = os.getenv("TRANSITIQ_API_CORS_ORIGINS", "http://localhost:3000")
        return cls(
            database_url=os.getenv("TRANSITIQ_API_DATABASE_URL") or os.getenv("TRANSITIQ_PG_URL"),
            model_dir=Path(os.getenv("TRANSITIQ_MODEL_DIR", "data/warehouse/ml/export")),
            mbta_api_key=os.getenv("MBTA_API_KEY") or None,
            anon_rate_per_minute=int(os.getenv("TRANSITIQ_API_ANON_RPM", "30")),
            default_key_rate_per_minute=int(os.getenv("TRANSITIQ_API_KEY_RPM", "300")),
            log_requests=os.getenv("TRANSITIQ_API_LOG_REQUESTS", "1") != "0",
            cors_origins=tuple(o.strip() for o in cors.split(",") if o.strip()),
            gtfs_dir=Path(os.getenv("TRANSITIQ_GTFS_DIR", "data/gtfs")),
            gtfs_url=os.getenv("TRANSITIQ_GTFS_URL", "https://cdn.mbta.com/MBTA_GTFS.zip") or None,
            gtfs_zip=Path(z) if (z := os.getenv("TRANSITIQ_GTFS_ZIP")) else None,
            guard_token=os.getenv("TRANSITIQ_GUARD_TOKEN") or None,
            vapid_private_key=os.getenv("TRANSITIQ_VAPID_PRIVATE_KEY") or None,
            vapid_subject=os.getenv("TRANSITIQ_VAPID_SUBJECT")
            or (
                f"mailto:{u}"
                if (u := os.getenv("TRANSITIQ_SMTP_USER"))
                else "mailto:transitiq@localhost"
            ),
            smtp_host=os.getenv("TRANSITIQ_SMTP_HOST", "smtp.gmail.com"),
            smtp_port=int(os.getenv("TRANSITIQ_SMTP_PORT", "587")),
            smtp_user=os.getenv("TRANSITIQ_SMTP_USER") or None,
            smtp_password=(os.getenv("TRANSITIQ_SMTP_PASSWORD") or "").replace(" ", "") or None,
            email_from=os.getenv("TRANSITIQ_EMAIL_FROM") or None,
            web_url=os.getenv("TRANSITIQ_WEB_URL", "http://localhost:3000"),
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            ask_model=os.getenv("TRANSITIQ_ASK_MODEL") or "gemini-3.5-flash-lite",
            ask_base_url=os.getenv("TRANSITIQ_ASK_BASE_URL")
            or "https://generativelanguage.googleapis.com/v1beta/openai",
            ask_database_url=os.getenv("TRANSITIQ_ASK_DATABASE_URL") or None,
            ask_per_minute=int(os.getenv("TRANSITIQ_ASK_PER_MINUTE", "3")),
            ask_per_day=int(os.getenv("TRANSITIQ_ASK_PER_DAY", "20")),
            ask_daily_budget=int(os.getenv("TRANSITIQ_ASK_DAILY_BUDGET", "150")),
        )
