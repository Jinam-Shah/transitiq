"""Turning what a rider types into a point (D-037).

Accepted, in order: "42.3601, -71.0589"; a Google Maps link (coordinates are read from the URL;
short maps.app.goo.gl links are followed first, and only Google hosts are followed); an MBTA
station or stop name or id; anything else goes to OpenStreetMap's Nominatim, restricted to the
MBTA area. Nominatim's policy allows about one request a second and no type-ahead, so lookups
happen only when a trip is planned, are cached for a day, and are spaced a second apart.
"""

from __future__ import annotations

import asyncio
import re
import time
from urllib.parse import unquote, urlparse

import httpx

from transitiq_api.cache import TTLCache

# the MBTA service area, roughly Worcester to Cape Ann to Providence (lon/lat)
VIEWBOX = "-71.95,42.95,-70.55,41.75"
COORDS = re.compile(r"(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)")
GOOGLE_HOSTS = ("google.com", "www.google.com", "maps.google.com", "goo.gl", "maps.app.goo.gl")


class PlaceError(Exception):
    pass


def in_area(lat: float, lon: float) -> bool:
    return 41.5 <= lat <= 43.2 and -72.2 <= lon <= -70.3


def coords_from_text(text: str) -> tuple[float, float] | None:
    """Plain "lat, lon", or the coordinates inside a Google Maps URL."""
    t = unquote(text.strip())
    for pattern in (
        r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)",
        r"@(-?\d+\.\d+),(-?\d+\.\d+)",
        r"[?&](?:q|ll|query|destination|center)=(-?\d+\.\d+),\s*(-?\d+\.\d+)",
    ):
        m = re.search(pattern, t)
        if m:
            return float(m.group(1)), float(m.group(2))
    m = COORDS.fullmatch(t)
    if m:
        return float(m.group(1)), float(m.group(2))
    return None


def name_from_google(url: str) -> str | None:
    m = re.search(r"/place/([^/@]+)", unquote(url))
    return m.group(1).replace("+", " ") if m else None


class Places:
    def __init__(
        self,
        http: httpx.AsyncClient,
        cache: TTLCache,
        user_agent: str,
        nominatim: str,
        min_interval: float = 1.05,
    ):
        self.min_interval = min_interval
        self.http = http
        self.cache = cache
        self.user_agent = user_agent
        self.nominatim = nominatim.rstrip("/")
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def resolve(self, text: str, stops=None) -> dict:
        """{label, lat, lon, source, alternatives} or PlaceError."""
        text = (text or "").strip()
        if not text:
            raise PlaceError("empty place")
        if len(text) > 500:
            raise PlaceError("place text is too long")
        if text.startswith("http"):
            return await self._google(text)
        c = coords_from_text(text)
        if c:
            return self._point(c, text, "coordinates")
        if stops is not None:
            hit = stops(text)
            if hit:
                return {**hit, "source": "mbta", "alternatives": []}
        return await self._search(text)

    def _point(self, c, label, source) -> dict:
        lat, lon = c
        if not in_area(lat, lon):
            raise PlaceError("that point is outside the MBTA area")
        return {"label": label, "lat": lat, "lon": lon, "source": source, "alternatives": []}

    async def _google(self, url: str) -> dict:
        host = (urlparse(url).hostname or "").lower()
        if not any(host == h or host.endswith("." + h) for h in GOOGLE_HOSTS):
            raise PlaceError("only Google Maps links are understood")
        c = coords_from_text(url)
        final = url
        if c is None:  # a short link: follow redirects, but only within Google

            async def load():
                current = url
                for _ in range(5):
                    r = await self.http.get(
                        current, follow_redirects=False, headers={"user-agent": self.user_agent}
                    )
                    if r.status_code not in (301, 302, 303, 307, 308):
                        return current
                    nxt = r.headers.get("location", "")
                    h = (urlparse(nxt).hostname or "").lower()
                    if not any(h == x or h.endswith("." + x) for x in GOOGLE_HOSTS):
                        raise PlaceError("that link does not lead to Google Maps")
                    current = nxt
                    if coords_from_text(current):
                        return current
                return current

            try:
                final, _ = await self.cache.get_or_set(("gmaps", url), 86_400, load)
            except httpx.HTTPError as exc:
                raise PlaceError("could not open that Google Maps link") from exc
            c = coords_from_text(final)
        if c is None:
            raise PlaceError(
                "no location found in that Google Maps link; share a pin or paste the coordinates"
            )
        return self._point(c, name_from_google(final) or "Pinned location", "google_maps")

    async def _search(self, text: str) -> dict:
        async def load():
            async with self._lock:  # Nominatim: at most about one request a second
                wait = self.min_interval - (time.monotonic() - self._last)
                if wait > 0:
                    await asyncio.sleep(wait)
                self._last = time.monotonic()
                r = await self.http.get(
                    f"{self.nominatim}/search",
                    params={
                        "q": text,
                        "format": "jsonv2",
                        "limit": "5",
                        "viewbox": VIEWBOX,
                        "bounded": "1",
                        "countrycodes": "us",
                    },
                    headers={"user-agent": self.user_agent, "accept-language": "en"},
                )
            if r.status_code != 200:
                raise PlaceError(f"address lookup failed ({r.status_code})")
            return [
                {
                    "label": x.get("display_name", "").split(", United States")[0],
                    "lat": float(x["lat"]),
                    "lon": float(x["lon"]),
                }
                for x in r.json()
            ]

        try:
            found, _ = await self.cache.get_or_set(("place", text.lower()), 86_400, load)
        except httpx.HTTPError as exc:
            raise PlaceError("address lookup is unavailable right now") from exc
        if not found:
            raise PlaceError(
                f'no place called "{text}" near Boston: '
                "pick a station or stop from the suggestions, or type a street address"
            )
        best, rest = found[0], found[1:]
        return {**best, "source": "openstreetmap", "alternatives": rest}
