"""Async Postgres access (psycopg 3 pool). Every query is parameterised; gold is only read."""

from __future__ import annotations

import logging
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

log = logging.getLogger(__name__)

API_SCHEMA = """
CREATE SCHEMA IF NOT EXISTS api;
CREATE TABLE IF NOT EXISTS api.api_keys (
    id serial PRIMARY KEY,
    name text NOT NULL,
    prefix text NOT NULL,
    key_hash text NOT NULL UNIQUE,
    rate_per_minute integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz
);
CREATE TABLE IF NOT EXISTS api.request_log (
    ts timestamptz NOT NULL DEFAULT now(),
    route text NOT NULL,
    status integer NOT NULL,
    duration_ms double precision NOT NULL,
    client text NOT NULL
);
CREATE INDEX IF NOT EXISTS request_log_ts ON api.request_log (ts);
-- Ask TransitIQ (D-040): counts and cost only; never the question or who asked
CREATE TABLE IF NOT EXISTS api.ask_log (
    ts timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL,
    cached boolean NOT NULL,
    duration_ms double precision NOT NULL,
    model text NOT NULL,
    model_calls integer NOT NULL,
    prompt_tokens integer NOT NULL,
    completion_tokens integer NOT NULL
);
CREATE INDEX IF NOT EXISTS ask_log_ts ON api.ask_log (ts);
"""


class Database:
    def __init__(self, url: str):
        self.pool = AsyncConnectionPool(
            url,
            min_size=1,
            max_size=5,
            open=False,
            kwargs={"autocommit": True, "row_factory": dict_row},
            check=AsyncConnectionPool.check_connection,  # Neon suspends idle computes
        )

    async def open(self) -> None:
        await self.pool.open(wait=True, timeout=30)
        async with self.pool.connection() as conn:
            await conn.execute(API_SCHEMA)

    async def close(self) -> None:
        await self.pool.close()

    async def fetch_all(self, sql: str, params: Any = None) -> list[dict]:
        async with self.pool.connection() as conn:
            cur = await conn.execute(sql, params)
            return await cur.fetchall()

    async def fetch_one(self, sql: str, params: Any = None) -> dict | None:
        rows = await self.fetch_all(sql, params)
        return rows[0] if rows else None

    async def execute(self, sql: str, params: Any = None) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(sql, params)
