"""A small async TTL cache that collapses concurrent misses and can serve stale data.

Live MBTA data is requested by many clients for the same few stops and routes; one upstream
call per key per TTL keeps us far inside the MBTA rate limit. If the upstream fails, a value up
to `stale_factor` x TTL old is served instead (marked stale) rather than an error.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any


class TTLCache:
    def __init__(self, stale_factor: float = 5.0, max_entries: int = 2000, clock=time.monotonic):
        self._data: dict[Any, tuple[float, float, Any]] = {}  # key -> (stored_at, ttl, value)
        self._locks: dict[Any, asyncio.Lock] = {}
        self.stale_factor = stale_factor
        self.max_entries = max_entries
        self.clock = clock
        self.hits = self.misses = self.stale_served = 0

    def _fresh(self, key) -> tuple[bool, Any]:
        item = self._data.get(key)
        if item and self.clock() - item[0] < item[1]:
            return True, item[2]
        return False, None

    async def get_or_set(
        self, key, ttl: float, factory: Callable[[], Awaitable[Any]]
    ) -> tuple[Any, bool]:
        """Returns (value, stale). Raises the factory's error only if nothing usable is cached."""
        ok, value = self._fresh(key)
        if ok:
            self.hits += 1
            return value, False
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            ok, value = self._fresh(key)  # another request filled it while we waited
            if ok:
                self.hits += 1
                return value, False
            self.misses += 1
            try:
                value = await factory()
            except Exception:
                item = self._data.get(key)
                if item and self.clock() - item[0] < item[1] * self.stale_factor:
                    self.stale_served += 1
                    return item[2], True
                raise
            if len(self._data) >= self.max_entries:
                oldest = min(self._data, key=lambda k: self._data[k][0])
                self._data.pop(oldest, None)
            self._data[key] = (self.clock(), ttl, value)
            return value, False
