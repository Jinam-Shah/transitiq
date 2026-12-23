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
    # door-to-door trips (D-037): the MBTA schedule and address lookup
    gtfs_dir: Path = Path("data/gtfs")
    gtfs_url: str | None = "https://cdn.mbta.com/MBTA_GTFS.zip"
    gtfs_zip: Path | None = None
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    geocoder_user_agent: str = "TransitIQ/0.9 (open-source transit planner)"
    geocoder_interval: float = 1.05  # seconds between Nominatim requests (their policy: 1/s)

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
            nominatim_url=os.getenv(
                "TRANSITIQ_NOMINATIM_URL", "https://nominatim.openstreetmap.org"
            ),
            geocoder_user_agent=os.getenv(
                "TRANSITIQ_GEOCODER_USER_AGENT", "TransitIQ/0.9 (open-source transit planner)"
            ),
        )
