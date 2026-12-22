"""transitiq-api: run the API and manage keys.

transitiq-api serve [--port 8000]
transitiq-api create-key --name "frontend" [--rpm 600]     # prints the key once
transitiq-api revoke-key tiq_AbC123                         # by its prefix
transitiq-api list-keys
transitiq-api stats [--hours 24]                            # p50/p95 latency per route
"""

from __future__ import annotations

import argparse
import sys

import psycopg

from transitiq_api.config import Settings
from transitiq_api.db import API_SCHEMA
from transitiq_api.security import new_key


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="transitiq-api", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    sv = sub.add_parser("serve", help="run the API with uvicorn")
    sv.add_argument("--host", default="0.0.0.0")  # noqa: S104 (container)
    sv.add_argument("--port", type=int, default=8000)
    ck = sub.add_parser("create-key", help="create an API key (shown once)")
    ck.add_argument("--name", required=True)
    ck.add_argument("--rpm", type=int, default=None, help="requests per minute")
    rk = sub.add_parser("revoke-key", help="revoke a key by its prefix")
    rk.add_argument("prefix")
    sub.add_parser("list-keys", help="list keys (prefixes only)")
    st = sub.add_parser("stats", help="request latency from api.request_log")
    st.add_argument("--hours", type=int, default=24)
    return p


def _connect(settings: Settings):
    if not settings.database_url:
        sys.exit("error: set TRANSITIQ_API_DATABASE_URL (or TRANSITIQ_PG_URL)")
    conn = psycopg.connect(settings.database_url, autocommit=True)
    conn.execute(API_SCHEMA)
    return conn


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    if args.command == "serve":
        import uvicorn

        uvicorn.run("transitiq_api.main:app", host=args.host, port=args.port, proxy_headers=True)
        return 0
    conn = _connect(settings)
    if args.command == "create-key":
        plain, prefix, digest = new_key()
        rpm = args.rpm or settings.default_key_rate_per_minute
        conn.execute(
            "INSERT INTO api.api_keys (name, prefix, key_hash, rate_per_minute) "
            "VALUES (%s, %s, %s, %s)",
            (args.name, prefix, digest, rpm),
        )
        print(f"API key for {args.name!r} ({rpm} requests/minute). Shown only now:\n{plain}")
        return 0
    if args.command == "revoke-key":
        cur = conn.execute(
            "UPDATE api.api_keys SET revoked_at = now() WHERE prefix = %s AND revoked_at IS NULL",
            (args.prefix,),
        )
        print(f"revoked {cur.rowcount} key(s)")
        return 0 if cur.rowcount else 1
    if args.command == "list-keys":
        rows = conn.execute(
            "SELECT prefix, name, rate_per_minute, created_at, revoked_at FROM api.api_keys "
            "ORDER BY created_at"
        ).fetchall()
        for prefix, name, rpm, created, revoked in rows:
            state = f"revoked {revoked:%Y-%m-%d}" if revoked else "active"
            print(f"{prefix}...  {name:<20} {rpm:>5}/min  created {created:%Y-%m-%d}  {state}")
        return 0
    rows = conn.execute(
        """
        SELECT route, count(*) AS n,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95,
               count(*) FILTER (WHERE status >= 500) AS errors
        FROM api.request_log WHERE ts >= now() - make_interval(hours => %s)
        GROUP BY route ORDER BY n DESC
        """,
        (args.hours,),
    ).fetchall()
    print(f"{'route':<34}{'requests':>9}{'p50 ms':>9}{'p95 ms':>9}{'5xx':>6}")
    for route, n, p50, p95, errors in rows:
        print(f"{route:<34}{n:>9}{p50:>9.1f}{p95:>9.1f}{errors:>6}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
