"""Per-client sliding-window rate limit (in memory; one API instance on the free tier, D-032)."""

from __future__ import annotations

import time
from collections import deque


class RateLimiter:
    def __init__(self, window_seconds: float = 60.0, clock=time.monotonic):
        self.window = window_seconds
        self.clock = clock
        self._hits: dict[str, deque] = {}

    def check(self, client: str, limit: int) -> tuple[bool, int, int]:
        """(allowed, remaining, retry_after_seconds) and records the hit when allowed."""
        now = self.clock()
        q = self._hits.setdefault(client, deque())
        while q and now - q[0] >= self.window:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, int(self.window - (now - q[0])) + 1)
            return False, 0, retry
        q.append(now)
        if len(self._hits) > 50_000:  # forget idle clients
            for k in [k for k, v in self._hits.items() if not v]:
                del self._hits[k]
        return True, limit - len(q), 0

    def remaining(self, client: str, limit: int) -> int:
        """How many more hits `client` may make now, without recording one."""
        now = self.clock()
        q = self._hits.get(client)
        used = sum(1 for t in q if now - t < self.window) if q else 0
        return max(0, limit - used)

    def undo(self, client: str) -> None:
        """Forget the client's latest hit (the request did not reach the costly part)."""
        q = self._hits.get(client)
        if q:
            q.pop()
