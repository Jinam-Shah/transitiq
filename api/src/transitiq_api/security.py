"""API keys: shown once, stored only as a SHA-256 hash (D-032)."""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass

PREFIX = "tiq_"


@dataclass(frozen=True)
class Client:
    id: str  # "key:<prefix>" or "ip:<address>"
    name: str
    rate_per_minute: int
    keyed: bool


def new_key() -> tuple[str, str, str]:
    """(plain key, display prefix, sha256 hash)."""
    plain = PREFIX + secrets.token_urlsafe(24)
    return plain, plain[:10], hash_key(plain)


def hash_key(plain: str) -> str:
    return hashlib.sha256(plain.encode()).hexdigest()


class KeyStore:
    """Looks keys up in api.api_keys, caching answers (including misses) for a minute."""

    def __init__(self, db, ttl: float = 60.0, clock=time.monotonic):
        self.db = db
        self.ttl = ttl
        self.clock = clock
        self._cache: dict[str, tuple[float, Client | None]] = {}

    async def lookup(self, plain: str) -> Client | None:
        digest = hash_key(plain)
        hit = self._cache.get(digest)
        if hit and self.clock() - hit[0] < self.ttl:
            return hit[1]
        row = await self.db.fetch_one(
            "SELECT name, prefix, rate_per_minute FROM api.api_keys "
            "WHERE key_hash = %s AND revoked_at IS NULL",
            (digest,),
        )
        client = (
            Client(f"key:{row['prefix']}", row["name"], row["rate_per_minute"], True)
            if row
            else None
        )
        self._cache[digest] = (self.clock(), client)
        return client

    async def create(self, name: str, rate_per_minute: int) -> tuple[str, str]:
        plain, prefix, digest = new_key()
        await self.db.execute(
            "INSERT INTO api.api_keys (name, prefix, key_hash, rate_per_minute) "
            "VALUES (%s, %s, %s, %s)",
            (name, prefix, digest, rate_per_minute),
        )
        return plain, prefix
