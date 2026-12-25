"""The read-only Postgres role Ask TransitIQ queries with (D-040).

`transitiq-api ask-role` creates it once (run it as the role that publishes gold, so the
default privileges cover tables the nightly publish re-creates). The API connects as it via
TRANSITIQ_ASK_DATABASE_URL and, before answering anything, checks the role really is limited:
no superuser or create rights, no write on any table, nothing readable outside `gold`.
"""

from __future__ import annotations

import datetime as dt
import decimal
import logging
import math
import uuid
from dataclasses import dataclass

from psycopg import sql as psql
from psycopg.rows import dict_row, tuple_row
from psycopg_pool import AsyncConnectionPool

from transitiq_api.ask.catalog import ALLOWED

log = logging.getLogger(__name__)

DEFAULT_ROLE = "transitiq_ask"


def role_statements(role: str, password: str, database: str) -> list[psql.Composable]:
    """Idempotent SQL that (re)creates the read-only role with SELECT on gold only."""
    r = psql.Identifier(role)
    stmts: list[psql.Composable] = [
        psql.SQL(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {name}) "
            "THEN CREATE ROLE {role} LOGIN; END IF; END $$"
        ).format(name=psql.Literal(role), role=r),
        psql.SQL(
            "ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
            "NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD {}"
        ).format(r, psql.Literal(password)),
        psql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(r),
        psql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(r),
        psql.SQL("ALTER ROLE {} SET idle_in_transaction_session_timeout = '10s'").format(r),
        psql.SQL("ALTER ROLE {} SET search_path = gold").format(r),
        psql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(psql.Identifier(database), r),
        psql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(psql.Identifier(database), r),
        psql.SQL("CREATE SCHEMA IF NOT EXISTS gold"),
        psql.SQL("GRANT USAGE ON SCHEMA gold TO {}").format(r),
        # tables published later (publish_pg drops and renames) get SELECT automatically
        psql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA gold GRANT SELECT ON TABLES TO {}").format(r),
    ]
    for table in sorted(ALLOWED):
        stmts.append(
            psql.SQL(
                "DO $$ BEGIN IF to_regclass({qualified}) IS NOT NULL THEN "
                "GRANT SELECT ON gold.{table} TO {role}; END IF; END $$"
            ).format(qualified=psql.Literal(f"gold.{table}"), table=psql.Identifier(table), role=r)
        )
    return stmts


SAFETY_SQL = """
WITH rel AS (
    SELECT c.oid, n.nspname, c.relname
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind IN ('r', 'v', 'm', 'p', 'f')
      AND n.nspname NOT IN ('pg_catalog', 'information_schema')
      AND n.nspname NOT LIKE 'pg_toast%%'
)
SELECT
    (SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls
       FROM pg_roles WHERE rolname = current_user) AS powerful,
    (SELECT coalesce(array_agg(nspname || '.' || relname), '{}') FROM rel
      WHERE has_table_privilege(oid, 'INSERT') OR has_table_privilege(oid, 'UPDATE')
         OR has_table_privilege(oid, 'DELETE') OR has_table_privilege(oid, 'TRUNCATE'))
      AS writable,
    (SELECT coalesce(array_agg(nspname || '.' || relname), '{}') FROM rel
      WHERE nspname <> 'gold' AND has_table_privilege(oid, 'SELECT')) AS readable_elsewhere,
    (SELECT coalesce(array_agg(nspname), '{}') FROM pg_namespace
      WHERE nspname NOT LIKE 'pg_temp%%' AND nspname NOT LIKE 'pg_toast_temp%%'
        AND has_schema_privilege(oid, 'CREATE')) AS can_create_in,
    (SELECT coalesce(array_agg(t), '{}') FROM unnest(%s::text[]) AS t
      WHERE to_regclass('gold.' || t) IS NULL
         OR NOT has_table_privilege(to_regclass('gold.' || t), 'SELECT')) AS missing
"""


@dataclass
class Safety:
    ok: bool
    problems: list[str]
    missing: list[str]


def judge(row: dict) -> Safety:
    problems = []
    if row["powerful"]:
        problems.append("role is a superuser or can create roles/databases")
    if row["writable"]:
        problems.append(f"role can write to {', '.join(row['writable'][:5])}")
    if row["readable_elsewhere"]:
        problems.append(f"role can read outside gold: {', '.join(row['readable_elsewhere'][:5])}")
    if row["can_create_in"]:
        problems.append(f"role can create objects in {', '.join(row['can_create_in'][:5])}")
    return Safety(not problems, problems, list(row["missing"]))


def jsonable(v):
    if v is None or isinstance(v, bool | int | str):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, decimal.Decimal):
        f = float(v)
        return int(f) if v == v.to_integral_value() and abs(f) < 2**53 else f
    if isinstance(v, dt.datetime | dt.date | dt.time):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    if isinstance(v, list | tuple):
        return [jsonable(x) for x in v]
    return str(v)


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool


class QueryFailed(RuntimeError):
    """Postgres rejected or cancelled the query; the message is safe to show the model."""


class ReadOnlyDatabase:
    def __init__(self, url: str, row_limit: int = 200, timeout_ms: int = 5000):
        self.row_limit = row_limit
        self.timeout_ms = int(timeout_ms)
        self.safety: Safety | None = None
        self.pool = AsyncConnectionPool(
            url,
            min_size=0,
            max_size=2,
            open=False,
            kwargs={"autocommit": True},
            check=AsyncConnectionPool.check_connection,
        )

    async def open(self) -> Safety:
        await self.pool.open(wait=False)
        async with self.pool.connection(timeout=30) as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(SAFETY_SQL, (sorted(ALLOWED),))
            self.safety = judge(await cur.fetchone())
        if not self.safety.ok:
            log.error("Ask TransitIQ disabled: %s", "; ".join(self.safety.problems))
        elif self.safety.missing:
            log.warning("Ask TransitIQ: no SELECT on gold.%s", ", gold.".join(self.safety.missing))
        return self.safety

    async def close(self) -> None:
        await self.pool.close()

    async def run(self, query: str) -> QueryResult:
        try:
            async with self.pool.connection(timeout=10) as conn:
                async with conn.transaction():
                    await conn.execute("SET TRANSACTION READ ONLY")
                    await conn.execute(
                        psql.SQL("SET LOCAL statement_timeout = {}").format(
                            psql.Literal(self.timeout_ms)
                        )
                    )
                    cur = conn.cursor(f"ask_{uuid.uuid4().hex[:8]}", row_factory=tuple_row)
                    await cur.execute(query)
                    rows = await cur.fetchmany(self.row_limit + 1)
                    columns = [d.name for d in (cur.description or [])]
                    await cur.close()
        except Exception as exc:  # psycopg errors carry Postgres's own message
            msg = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
            if "statement timeout" in msg or "canceling statement" in msg:
                msg = f"the query took longer than {self.timeout_ms // 1000} s"
            raise QueryFailed(msg[:300]) from exc
        truncated = len(rows) > self.row_limit
        return QueryResult(
            columns=columns,
            rows=[[jsonable(v) for v in r] for r in rows[: self.row_limit]],
            truncated=truncated,
        )

    async def coverage(self) -> str:
        """A one-line description of which dates the tables hold, for the prompt."""
        parts = []
        checks = [
            ("bunching events", "SELECT min(service_date), max(service_date) "
             "FROM gold.fact_bunching_event"),
            ("weather", "SELECT min(local_date), max(local_date) FROM gold.dim_weather_hour"),
        ]  # fmt: skip
        for label, q in checks:
            try:
                res = await self.run(q)
            except QueryFailed:
                continue
            if res.rows and res.rows[0][0]:
                parts.append(f"{label} {res.rows[0][0]} to {res.rows[0][1]}")
        return (
            "; ".join(parts)
            + ("; " if parts else "")
            + ("reliability marts aggregate all loaded history")
        )
