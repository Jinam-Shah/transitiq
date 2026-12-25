"""transitiq-api: run the API and manage keys.

transitiq-api serve [--port 8000]
transitiq-api create-key --name "frontend" [--rpm 600]     # prints the key once
transitiq-api revoke-key tiq_AbC123                         # by its prefix
transitiq-api list-keys
transitiq-api stats [--hours 24]                            # p50/p95 latency per route
transitiq-api vapid-keys                                    # Web Push keys for .env (D-039)
transitiq-api ask-role [--role transitiq_ask]               # read-only role for Ask (D-040)
transitiq-api ask "Which line is most on time?"             # one question, from the terminal
transitiq-api ask-eval [--set dev|holdout] [--out file.json] # the evaluation set (real model)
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
    sub.add_parser("vapid-keys", help="new Web Push (VAPID) keys to put in .env")
    ar = sub.add_parser("ask-role", help="create the read-only role Ask TransitIQ uses")
    ar.add_argument("--role", default="transitiq_ask")
    ar.add_argument(
        "--password", default=None, help="default: TRANSITIQ_ASK_PASSWORD, else a new random one"
    )
    aq = sub.add_parser("ask", help="ask one question (uses GEMINI_API_KEY and the role)")
    aq.add_argument("question")
    ae = sub.add_parser("ask-eval", help="run the Ask TransitIQ evaluation set")
    ae.add_argument("--out", default=None, help="write every outcome to this JSON file")
    ae.add_argument("--only", default=None, help="comma-separated question ids")
    ae.add_argument("--set", default=None, choices=["dev", "holdout"], help="one part of the set")
    ae.add_argument("--pause", type=float, default=4.0, help="seconds between questions")
    return p


def vapid_keys() -> tuple[str, str]:
    """(public, private) as base64url: the browser needs the public, the API the private."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    raw_public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    raw_private = key.private_numbers().private_value.to_bytes(32, "big")

    def b64(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

    return b64(raw_public), b64(raw_private)


def ask_role(settings: Settings, role: str, password: str | None) -> int:
    """Create or refresh the read-only role; print the URL for TRANSITIQ_ASK_DATABASE_URL."""
    import os
    import secrets
    from urllib.parse import quote, urlsplit, urlunsplit

    from psycopg.rows import dict_row

    from transitiq_api.ask.catalog import ALLOWED
    from transitiq_api.ask.readonly import SAFETY_SQL, judge, role_statements

    if not settings.database_url:
        sys.exit("error: set TRANSITIQ_API_DATABASE_URL (the role that publishes gold)")
    password = password or os.getenv("TRANSITIQ_ASK_PASSWORD") or secrets.token_urlsafe(18)
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        database = conn.info.dbname
        for stmt in role_statements(role, password, database):
            conn.execute(stmt)
    parts = urlsplit(settings.database_url)
    host = parts.hostname or "localhost"
    netloc = f"{quote(role)}:{quote(password, safe='')}@{host}" + (
        f":{parts.port}" if parts.port else ""
    )
    url = urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.cursor(row_factory=dict_row)
        cur.execute(SAFETY_SQL, (sorted(ALLOWED),))
        safety = judge(cur.fetchone())
    if not safety.ok:
        print("WARNING: the role is not read-only: " + "; ".join(safety.problems))
        return 1
    note = (
        f" (gold tables not published yet: {', '.join(safety.missing)})" if safety.missing else ""
    )
    print(f"Role {role!r} is read-only: SELECT on gold only{note}.")
    print("Put this in .env (it holds a password: never commit it):")
    print(f"TRANSITIQ_ASK_DATABASE_URL={url}")
    return 0


async def ask_command(settings: Settings, args) -> int:
    import json

    import httpx

    from transitiq_api.ask.agent import Agent
    from transitiq_api.ask.evaluate import load_questions, run_eval
    from transitiq_api.ask.model import OpenAICompatible
    from transitiq_api.ask.readonly import ReadOnlyDatabase

    if not settings.ask_database_url:
        sys.exit("error: set TRANSITIQ_ASK_DATABASE_URL (run `transitiq-api ask-role` first)")
    if not settings.gemini_api_key:
        sys.exit("error: set GEMINI_API_KEY")
    db = ReadOnlyDatabase(settings.ask_database_url)
    safety = await db.open()
    if not safety.ok:
        sys.exit("error: the Ask role is not read-only: " + "; ".join(safety.problems))
    async with httpx.AsyncClient() as http:
        model = OpenAICompatible(
            http, settings.gemini_api_key, settings.ask_model, settings.ask_base_url
        )
        agent = Agent(model, db)
        try:
            if args.command == "ask":
                a = await agent.ask(args.question)
                print(a.answer)
                if a.sql:
                    print(f"\nSQL:\n{a.sql}")
                if a.rows:
                    print(f"\n{' | '.join(a.columns)}")
                    for row in a.rows[:20]:
                        print(" | ".join("" if v is None else str(v) for v in row))
                print(f"\n[{a.status}, {a.ms:.0f} ms, {a.usage.calls} model calls]")
                return 0 if a.status != "failed" else 1
            questions = load_questions()
            if args.set:
                questions = [q for q in questions if q["set"] == args.set]
            if args.only:
                wanted = set(args.only.split(","))
                questions = [q for q in questions if q["id"] in wanted]

            def show(o):
                mark = "ok  " if o.correct else "MISS"
                print(f"{mark} {o.id:<22} {o.status:<12} {o.ms:>6} ms  {o.note}", flush=True)

            report = await run_eval(agent, db, questions, args.pause, show)
        finally:
            await db.close()
    summary = report.summary()
    print(json.dumps(summary, indent=2))
    if args.out:
        from dataclasses import asdict

        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(
                {"summary": summary, "outcomes": [asdict(o) for o in report.outcomes]}, f, indent=2
            )
    return 0


def _connect(settings: Settings):
    if not settings.database_url:
        sys.exit("error: set TRANSITIQ_API_DATABASE_URL (or TRANSITIQ_PG_URL)")
    conn = psycopg.connect(settings.database_url, autocommit=True)
    conn.execute(API_SCHEMA)
    return conn


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    if args.command == "vapid-keys":
        public, private = vapid_keys()
        print("# Web Push keys for .env (keep the private one secret, never commit it)")
        print(f"TRANSITIQ_VAPID_PUBLIC_KEY={public}")
        print(f"TRANSITIQ_VAPID_PRIVATE_KEY={private}")
        return 0
    if args.command == "ask-role":
        return ask_role(settings, args.role, args.password)
    if args.command in ("ask", "ask-eval"):
        import asyncio

        return asyncio.run(ask_command(settings, args))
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
