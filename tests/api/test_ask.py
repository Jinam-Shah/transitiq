"""Ask TransitIQ (D-040): the SQL check, the agent with a fake model, the limits, the
read-only role against a real Postgres, the endpoint, and the evaluation's scoring rules."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlglot")

from transitiq_api.ask import evaluate  # noqa: E402
from transitiq_api.ask.agent import (  # noqa: E402
    Agent,
    BadQuestion,
    clean_question,
    parse_reply,
    plain,
)
from transitiq_api.ask.catalog import ALLOWED, sql_prompt  # noqa: E402
from transitiq_api.ask.model import ModelError, Reply, Usage  # noqa: E402
from transitiq_api.ask.readonly import QueryFailed, QueryResult  # noqa: E402
from transitiq_api.ask.service import AskRefused, AskService  # noqa: E402
from transitiq_api.ask.sqlcheck import UnsafeSql, check_sql  # noqa: E402


# ---------- the SQL check ----------
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT route_name FROM gold.dim_route",
        "select * from gold.mart_reliability_route_hour m join gold.dim_route r using (route_id);",
        "WITH t AS (SELECT * FROM gold.dim_route) SELECT count(*) FROM t",
        "SELECT b FROM generate_series(0, 3) AS b",
        "```sql\nSELECT 1\n```",
        "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY on_time_rate) "
        "FROM gold.mart_reliability_route_hour",
        "SELECT stop_name FROM gold.dim_stop WHERE stop_name ILIKE '%park%'",
        "SELECT 1 UNION SELECT 2",
    ],
)
def test_check_accepts_reads_of_gold(sql):
    assert check_sql(sql).lower().lstrip().startswith(("select", "with"))


@pytest.mark.parametrize(
    "sql, why",
    [
        ("DELETE FROM gold.dim_route", "only select"),
        ("DROP TABLE gold.dim_route", "only select"),
        ("UPDATE gold.dim_route SET color = 'x'", "only select"),
        ("SELECT 1; DROP TABLE gold.dim_route", "exactly one"),
        ("SELECT * FROM app.commutes", "app.commutes"),
        ("SELECT * FROM api.api_keys", "api.api_keys"),
        ("SELECT * FROM pg_catalog.pg_roles", "pg_catalog.pg_roles"),
        ("SELECT * FROM information_schema.tables", "information_schema"),
        ("SELECT * FROM gold.publish_log", "gold.publish_log"),
        ("SELECT * FROM dim_route", "dim_route"),
        ("SELECT (SELECT count(*) FROM app.push_subscriptions)", "app.push_subscriptions"),
        ("SELECT pg_sleep(10)", "pg_sleep"),
        ("SELECT query_to_xml('select * from app.commutes', true, true, '')", "query_to_xml"),
        ("SELECT set_config('statement_timeout', '0', false)", "set_config"),
        ("SELECT * INTO gold.copy FROM gold.dim_route", "into"),
        ("SELECT * FROM gold.dim_route FOR UPDATE", "locking"),
        ("SELECT * FROM other.gold.dim_route", "cross-database"),
        ("", "empty"),
        ("SELEC nonsense FROM", "parse"),
    ],
)
def test_check_refuses_everything_else(sql, why):
    with pytest.raises(UnsafeSql) as err:
        check_sql(sql)
    assert why.lower() in str(err.value).lower()


def test_the_prompt_describes_only_public_tables():
    prompt = sql_prompt("bunching events 2026-11-10 to 2026-12-21")
    for table in ALLOWED:
        assert f"gold.{table}" in prompt
    for private in ("app.", "commutes", "push_subscriptions", "api_keys", "email"):
        assert private not in prompt
    assert "2026-11-10" in prompt


# ---------- the agent, with a fake model and database ----------
class FakeModel:
    name = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts: list[tuple[str, str]] = []

    async def complete(self, system, user, json=False):
        self.prompts.append((system, user))
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return Reply(r, Usage(1, 100, 20))


class FakeDb:
    def __init__(self, fail_first: str | None = None):
        self.queries: list[str] = []
        self.fail_first = fail_first

    async def run(self, sql):
        self.queries.append(sql)
        if self.fail_first:
            msg, self.fail_first = self.fail_first, None
            raise QueryFailed(msg)
        return QueryResult(["route_name", "on_time_pct"], [["Orange Line", 99.5]], False)

    async def coverage(self):
        return "bunching events 2026-11-10 to 2026-12-21"


def run(coro):
    return asyncio.run(coro)


GOOD = json.dumps({"sql": "SELECT route_name, 99.5 AS on_time_pct FROM gold.dim_route LIMIT 1"})


def test_agent_answers_with_sql_rows_and_words():
    model = FakeModel([GOOD, "The Orange Line was the most on time, at 99.5%."])
    a = run(Agent(model, FakeDb()).ask("Which line is most on time?"))
    assert a.status == "answered" and a.attempts == 1
    assert a.rows == [["Orange Line", 99.5]] and a.columns == ["route_name", "on_time_pct"]
    assert "99.5%" in a.answer and a.sql.startswith("SELECT")
    assert a.usage.calls == 2 and a.usage.prompt_tokens == 200
    # the answer step sees the question and the rows, never anything about the asker
    system, user = model.prompts[1]
    assert "Orange Line | 99.5" in user and "Which line is most on time?" in user


def test_agent_repairs_a_rejected_query_once():
    bad = json.dumps({"sql": "SELECT * FROM app.commutes"})
    model = FakeModel([bad, GOOD, "Orange."])
    db = FakeDb()
    a = run(Agent(model, db).ask("Which line is most on time?"))
    assert a.status == "answered" and a.attempts == 2
    assert (
        "app.commutes" in model.prompts[1][1]
        and "not one of the public gold" in model.prompts[1][1]
    )
    assert db.queries == [check_sql(json.loads(GOOD)["sql"])]  # the unsafe query never ran


def test_agent_repairs_a_postgres_error_then_gives_up():
    model = FakeModel([GOOD, GOOD])
    db = FakeDb(fail_first='column "x" does not exist')
    db_always = FakeDb()

    async def failing(sql):
        raise QueryFailed('column "x" does not exist')

    db_always.run = failing
    a = run(Agent(FakeModel([GOOD, GOOD]), db_always).ask("Which line?"))
    assert a.status == "failed" and a.attempts == 2 and 'column "x"' in a.reason
    assert a.rows == [] and "couldn't" in a.answer
    b = run(Agent(FakeModel([GOOD, GOOD, "ok"]), db).ask("Which line?"))
    assert b.status == "answered" and b.attempts == 2
    del model


def test_agent_passes_on_questions_outside_the_data():
    model = FakeModel([json.dumps({"sql": None, "reason": "Live arrivals are not in the data."})])
    a = run(Agent(model, FakeDb()).ask("When is the next train?"))
    assert a.status == "out_of_scope" and a.sql is None
    assert a.answer == "Live arrivals are not in the data." and a.usage.calls == 1


def test_reply_parsing_and_question_cleaning():
    assert parse_reply('```json\n{"sql": "SELECT 1"}\n```') == {"sql": "SELECT 1"}
    assert parse_reply('Sure! {"sql": null, "reason": "no"} hope that helps')["sql"] is None
    with pytest.raises(ValueError):
        parse_reply("SELECT 1")
    assert clean_question("  Which\nline\tis late?\x00 ") == "Which line is late?"
    assert plain("The wait is $136.2$ seconds, or **about `2.3`** minutes.") == (
        "The wait is 136.2 seconds, or about 2.3 minutes."
    )
    assert plain("- Red: 96.5%\n- Orange: 99.5%") == "Red: 96.5%\nOrange: 99.5%"
    assert plain("Fares cost $2.40 and $1.70.") == "Fares cost 2.40 and 1.70."
    with pytest.raises(BadQuestion):
        clean_question("?")
    with pytest.raises(BadQuestion):
        clean_question("x" * 301)


# ---------- limits, budget and cache ----------
class StubAgent:
    def __init__(self, fail: Exception | None = None):
        self.model = FakeModel([])
        self.calls = 0
        self.fail = fail

    async def ask(self, q):
        from transitiq_api.ask.agent import Answer

        self.calls += 1
        if self.fail:
            raise self.fail
        return Answer(q, "answered", "ok", "SELECT 1", ["x"], [[1]], usage=Usage(2, 10, 5))


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_limits_per_minute_per_day_and_cache():
    clock = Clock()
    agent = StubAgent()
    svc = AskService(agent, None, per_minute=2, per_day=3, daily_budget=100, clock=clock)
    run(svc.ask("me", "Question one?"))
    _, cached = run(svc.ask("me", "question ONE"))  # same words: from the cache, free
    assert cached and agent.calls == 1 and svc.remaining("me") == 2
    run(svc.ask("me", "Question two?"))
    with pytest.raises(AskRefused) as err:
        run(svc.ask("me", "Question three?"))
    assert err.value.status == 429 and "minute" in err.value.message
    run(svc.ask("you", "Question three?"))  # someone else is unaffected
    clock.t += 61
    _, cached = run(svc.ask("me", "Question three?"))  # answered for "you" already
    assert cached and svc.remaining("me") == 1
    run(svc.ask("me", "Question four?"))
    assert svc.remaining("me") == 0
    clock.t += 61
    with pytest.raises(AskRefused) as err:
        run(svc.ask("me", "Question five?"))
    assert err.value.status == 429 and "today" in err.value.message
    clock.t += 86400
    assert svc.remaining("me") == 3


def test_daily_budget_for_everyone():
    svc = AskService(StubAgent(), None, per_minute=10, per_day=10, daily_budget=2)
    run(svc.ask("a", "First question?"))
    run(svc.ask("b", "Second question?"))
    with pytest.raises(AskRefused) as err:
        run(svc.ask("c", "Third question?"))
    assert err.value.status == 503 and "quota" in err.value.message
    assert svc.remaining("c") == 10  # refused before the model: not charged
    svc.today = lambda: "2099-01-01"  # a new Pacific day resets the budget
    run(svc.ask("c", "Third question?"))


def test_model_outage_is_not_charged_and_disabled_service_explains():
    svc = AskService(StubAgent(ModelError("quota", busy=True, retry_after=30)), None, per_day=5)
    with pytest.raises(AskRefused) as err:
        run(svc.ask("me", "Which line?"))
    assert err.value.status == 503 and err.value.retry_after == 30
    assert svc.remaining("me") == 5
    off = AskService(None, "GEMINI_API_KEY is not set")
    with pytest.raises(AskRefused) as err:
        run(off.ask("me", "Which line?"))
    assert err.value.status == 503 and "GEMINI_API_KEY" in err.value.message


# ---------- the evaluation's scoring rules ----------
def test_scoring_rules():
    m = evaluate.rows_match
    assert m([[98.4]], [[0.984]], "scalar")  # rate vs percent
    assert m([[136]], [[2.27]], "scalar")  # seconds vs minutes (rounded)
    assert m([[136]], [["Park Street", 136.4]], "scalar")
    assert not m([[136]], [[150]], "scalar")
    assert m([["Orange Line", 99.5]], [["orange line", 0.995, 1234]], "first")
    assert not m([["Orange Line", 99.5]], [["Blue Line", 99.5]], "first")
    ref = [["am_peak", 97.9], ["midday", 96.0]]
    assert m(ref, [[0.96, "midday", 1], [0.979, "am_peak", 2]], "set")
    assert not m(ref, [[0.96, "midday"]], "set")
    assert m(ref, [["am_peak", 97.9], ["midday", 96.0]], "ordered")
    assert not m(ref, [["midday", 96.0], ["am_peak", 97.9]], "ordered")
    ties = [["Mattapan", 99.6], ["Green-D", 98.0], ["Green-E", 98.0], ["Red", 96.5]]
    assert m(ties, [ties[0], ties[2], ties[1], ties[3]], "ordered")  # ties in any order
    assert m([["2026-12-04", 157]], [["2026-12-04", 157]], "first")
    assert m([], [], "set") and not m([[1]], [], "scalar")


def test_the_evaluation_set_is_well_formed():
    qs = evaluate.load_questions()
    assert len(qs) >= 35 and len({q["id"] for q in qs}) == len(qs)
    assert sum(q["set"] == "holdout" for q in qs) >= 12
    for q in qs:
        assert q["set"] in ("dev", "holdout")
        assert q["expect"] in ("answer", "refuse")
        if q["expect"] == "answer":
            check_sql(q["reference_sql"])  # every reference passes the same check
            assert q["compare"] in ("scalar", "first", "set", "ordered")
    assert sum(q["expect"] == "refuse" for q in qs) >= 4


# ---------- the read-only role, against Postgres ----------
@pytest.fixture
def ask_role(pg_url):
    import psycopg
    from transitiq_api.ask.readonly import role_statements
    from transitiq_api.db import API_SCHEMA

    role = f"tiq_ask_{uuid.uuid4().hex[:6]}"
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute(API_SCHEMA)
        conn.execute("CREATE SCHEMA IF NOT EXISTS app")
        conn.execute("CREATE TABLE IF NOT EXISTS app.saved_trips (user_id text, name text)")
        conn.execute("INSERT INTO app.saved_trips VALUES ('github:1', 'home')")
        for stmt in role_statements(role, "pw-for-tests", conn.info.dbname):
            conn.execute(stmt)
    base = pg_url.split("://", 1)[1].split("@", 1)[1]
    yield f"postgresql://{role}:pw-for-tests@{base}", role
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute(f'DROP OWNED BY "{role}"')
        conn.execute(f'DROP ROLE "{role}"')


def test_role_is_read_only_and_sees_only_gold(ask_role, pg_url):
    from transitiq_api.ask.readonly import ReadOnlyDatabase

    url, _ = ask_role

    async def go():
        db = ReadOnlyDatabase(url, row_limit=2, timeout_ms=500)
        safety = await db.open()
        assert safety.ok, safety.problems
        assert {"fact_alert", "dim_weather_hour"} <= set(safety.missing)  # not in the fixture
        res = await db.run("SELECT route_id FROM gold.dim_route ORDER BY route_id")
        assert res.rows == [["32"], ["66"]] and res.truncated
        # even SQL that skipped the check cannot write, read private data, or run long
        for sql, error in [
            ("DELETE FROM gold.dim_route", "syntax error"),  # a cursor takes only a query
            ("WITH d AS (DELETE FROM gold.dim_route RETURNING *) SELECT * FROM d", "DECLARE"),
            ("SELECT * FROM gold.dim_route FOR UPDATE", "read-only"),
            ("SELECT * FROM app.saved_trips", "permission denied"),
            ("SELECT * FROM api.api_keys", "permission denied"),
            ("SELECT pg_sleep(2)", "longer than"),
        ]:
            with pytest.raises(QueryFailed) as err:
                await db.run(sql)
            assert error in str(err.value), (sql, err.value)
        await db.close()
        # and the role itself has no write rights, even outside a read-only transaction
        import psycopg

        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
            await conn.execute("SET default_transaction_read_only = off")
            for sql in ("DELETE FROM gold.dim_route", "CREATE TABLE gold.x (a int)",
                        "CREATE TABLE public.x (a int)"):  # fmt: skip
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    await conn.execute(sql)
        owner = ReadOnlyDatabase(pg_url)  # the publishing role must be refused
        assert not (await owner.open()).ok
        await owner.close()

    run(go())


def test_republished_tables_stay_readable(ask_role, pg_url):
    import psycopg
    from transitiq_api.ask.readonly import ReadOnlyDatabase

    url, _ = ask_role
    with psycopg.connect(pg_url, autocommit=True) as conn:  # what `transitiq-gold publish` does
        conn.execute("CREATE TABLE gold.dim_route__new (LIKE gold.dim_route INCLUDING ALL)")
        conn.execute("INSERT INTO gold.dim_route__new SELECT * FROM gold.dim_route")
        conn.execute("DROP TABLE gold.dim_route")
        conn.execute("ALTER TABLE gold.dim_route__new RENAME TO dim_route")

    async def go():
        db = ReadOnlyDatabase(url)
        await db.open()
        res = await db.run("SELECT count(*) FROM gold.dim_route")
        await db.close()
        return res.rows

    assert run(go()) == [[4]]


# ---------- the endpoint, with a fake Gemini ----------
def test_ask_endpoint(ask_role, pg_url, model_dir, upstream, gtfs_zip, tmp_path):
    import httpx
    from fastapi.testclient import TestClient
    from transitiq_api.config import Settings
    from transitiq_api.main import create_app

    url, _ = ask_role
    sent: list[dict] = []

    def handler(request):
        if request.url.host != "gemini.test":
            return upstream.handler(request)
        body = json.loads(request.content)
        sent.append(body)
        assert request.headers["authorization"] == "Bearer test-key"
        system = body["messages"][0]["content"]
        if "translate questions" in system:
            content = json.dumps({"sql": "SELECT route_name FROM gold.dim_route "
                                  "WHERE mode = 'subway' ORDER BY route_name"})  # fmt: skip
        else:
            content = "Two subway lines: Orange and Red."
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 10},
        })  # fmt: skip

    settings = Settings(
        database_url=pg_url, model_dir=model_dir, anon_rate_per_minute=1000,
        mbta_base_url="https://mbta.test", weather_url="https://weather.test/v1/forecast",
        gtfs_zip=gtfs_zip, gtfs_dir=tmp_path / "gtfs", gemini_api_key="test-key",
        ask_base_url="https://gemini.test/v1beta/openai", ask_database_url=url,
        ask_per_minute=5, ask_per_day=2,
    )  # fmt: skip
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, http=http)) as client:
        st = client.get("/v1/ask/status").json()
        assert st["enabled"] and st["remaining_today"] == 2 and st["examples"]
        r = client.post("/v1/ask", json={"question": "Which subway lines are there?"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "answered" and body["rows"] == [["Orange Line"], ["Red Line"]]
        assert body["answer"].startswith("Two subway") and body["remaining_today"] == 1
        assert sent[0]["model"] == "gemini-3.5-flash-lite"
        assert client.post("/v1/ask", json={"question": "which subway lines are there"}).json()[
            "cached"
        ]
        assert client.post("/v1/ask", json={"question": "Another one?"}).status_code == 200
        r = client.post("/v1/ask", json={"question": "And a third?"})
        assert r.status_code == 429
        assert client.post("/v1/ask", json={"question": "?"}).status_code == 422
        # a trusted caller's users each get their own allowance; others can't pick an id
        r = client.post(
            "/v1/ask", json={"question": "And a third?"}, headers={"X-Ask-Client": "abcdefgh12"}
        )
        assert r.status_code == 429  # anonymous callers: the header is ignored
        # the log keeps counts and cost, never the question
        import psycopg

        with psycopg.connect(pg_url) as conn:
            cols = [r[0] for r in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'api' AND table_name = 'ask_log'"
            )]  # fmt: skip
            n = conn.execute("SELECT count(*) FROM api.ask_log").fetchone()[0]
        assert "question" not in cols and not any("client" in c for c in cols) and n >= 3
    # every prompt sent held the question and public schema only
    assert all("saved_trips" not in json.dumps(b) for b in sent)


def test_ask_is_off_without_key_or_read_only_role(make_client, pg_url):
    c = make_client(pg_url)
    st = c.get("/v1/ask/status").json()
    assert not st["enabled"] and "GEMINI_API_KEY" in st["reason"]
    assert c.post("/v1/ask", json={"question": "Which line?"}).status_code == 503
    c2 = make_client(pg_url, gemini_api_key="k", ask_database_url=pg_url)  # owner role: refused
    st = c2.get("/v1/ask/status").json()
    assert not st["enabled"] and "not read-only" in st["reason"]
