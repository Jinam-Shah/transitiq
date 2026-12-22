"""Hourly weather forecast for Boston from Open-Meteo (free, no key; CC BY 4.0), cached 30 min.

The model was trained on observed hourly weather (D-027); the planner feeds it the forecast
for the hour of travel, with the same variables and units.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from transitiq_api.cache import TTLCache

BOSTON = {"latitude": 42.3601, "longitude": -71.0589}
VARS = {
    "temperature_2m": "temperature_c",
    "precipitation": "precipitation_mm",
    "snowfall": "snowfall_cm",
    "snow_depth": "snow_depth_m",
    "wind_gusts_10m": "wind_gusts_kmh",
}


class WeatherClient:
    def __init__(self, http: httpx.AsyncClient, cache: TTLCache, url: str):
        self.http = http
        self.cache = cache
        self.url = url

    async def forecast(self) -> tuple[dict[datetime, dict], bool]:
        """{utc hour: {feature: value}} for the next 16 days."""

        async def load():
            params = {
                **BOSTON,
                "hourly": ",".join(VARS),
                "timezone": "UTC",
                "forecast_days": 16,
                "past_days": 1,
            }
            r = await self.http.get(self.url, params=params)
            r.raise_for_status()
            hourly = r.json()["hourly"]
            out = {}
            for i, t in enumerate(hourly["time"]):
                hour = datetime.fromisoformat(t).replace(tzinfo=UTC)
                out[hour] = {name: hourly[var][i] for var, name in VARS.items()}
            return out

        return await self.cache.get_or_set("forecast", 1800.0, load)


def weather_at(forecast: dict[datetime, dict] | None, at: datetime) -> dict | None:
    if not forecast:
        return None
    hour = at.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    return forecast.get(hour)
