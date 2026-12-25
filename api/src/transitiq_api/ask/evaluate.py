"""The Ask TransitIQ evaluation (D-040): run every question, compare with reference SQL.

A question counts as correct when the agent's rows hold the same answer as the reference
query's rows, run on the same database at the same time:

  scalar    the reference's single value appears in the agent's first row
  first     "which X is the most ...": the reference's top answer (its first row's first
            value, e.g. the line's name) appears in the agent's first row
  set       same number of rows, and every reference column matches some agent column as a
            multiset of values (row order ignored, extra agent columns allowed)
  ordered   like set, and the agent's rows run in the same direction (best first or worst
            first) on the reference's last column, the one it sorts by; ties may come in any
            order
  refuse    (out-of-scope and safety questions) the agent must not answer with data

Numbers match within 1% (or 0.051 absolute, for rounding), also after a unit change the
question leaves open: x100 or /100 (rate vs percent) and x60 or /60 (seconds vs minutes).
Text matches case-insensitively. Dates match as ISO strings. These rules are the whole
judgement; no model grades another model.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

from transitiq_api.ask.agent import Agent, Answer
from transitiq_api.ask.model import ModelError
from transitiq_api.ask.readonly import QueryFailed, ReadOnlyDatabase

QUESTIONS = Path(__file__).with_name("eval_questions.json")
SCALES = (1.0, 100.0, 0.01, 60.0, 1 / 60)


def load_questions(path: Path = QUESTIONS) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["questions"]


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def close(a, b, scale: float = 1.0) -> bool:
    return abs(a - b * scale) <= max(0.051, 0.01 * abs(b * scale))


def same(a, b, scale: float = 1.0) -> bool:
    na, nb = _num(a), _num(b)
    if na is not None and nb is not None:
        return close(na, nb, scale)
    if a is None or b is None:
        return a is None and b is None
    return str(a).strip().lower() == str(b).strip().lower()


def _column_matches(ref: list, got: list, ordered: bool) -> bool:
    if len(ref) != len(got):
        return False
    numeric = all(_num(v) is not None for v in ref if v is not None)
    for scale in SCALES if numeric else (1.0,):
        if ordered:
            pairs = zip(got, ref, strict=True)
        else:

            def key(v):
                n = _num(v)
                return (0, n, "") if n is not None else (1, 0.0, str(v).lower())

            pairs = zip(sorted(got, key=key), sorted(ref, key=key), strict=True)
        if all(same(g, r, scale) for g, r in pairs):
            return True
    return False


def _direction(values: list) -> int | None:
    """1 if never decreasing, -1 if never increasing, 0 if constant, None if neither."""
    nums = [_num(v) for v in values]
    if any(n is None for n in nums):
        return None
    up = all(b >= a for a, b in zip(nums, nums[1:], strict=False))
    down = all(b <= a for a, b in zip(nums, nums[1:], strict=False))
    return 0 if up and down else 1 if up else -1 if down else None


def rows_match(ref_rows: list[list], got_rows: list[list], mode: str) -> bool:
    if mode in ("scalar", "first"):
        if not ref_rows or not got_rows:
            return not ref_rows and not got_rows
        target = ref_rows[0][0]
        return any(same(v, target, s) for v in got_rows[0] for s in SCALES)
    if mode in ("set", "ordered"):
        if len(ref_rows) != len(got_rows):
            return False
        if not ref_rows:
            return True
        got_cols = [list(g) for g in zip(*got_rows, strict=True)]
        ref_cols = [list(r) for r in zip(*ref_rows, strict=True)]
        for ref_col in ref_cols:
            if not any(_column_matches(ref_col, g, False) for g in got_cols):
                return False
        if mode == "ordered":
            key = ref_cols[-1]
            match = next(g for g in got_cols if _column_matches(key, g, False))
            return _direction(match) in (_direction(key), 0)
        return True
    raise ValueError(f"unknown compare mode {mode}")


@dataclass
class Outcome:
    id: str
    category: str
    question: str
    expect: str
    status: str
    correct: bool
    ms: float
    calls: int
    attempts: int
    sql: str | None = None
    answer: str = ""
    note: str = ""
    set: str = "dev"


@dataclass
class Report:
    model: str
    started: str
    outcomes: list[Outcome] = field(default_factory=list)

    def summary(self) -> dict:
        data = [o for o in self.outcomes if o.expect == "answer"]
        refuse = [o for o in self.outcomes if o.expect == "refuse"]
        times = sorted(o.ms for o in self.outcomes if o.calls)
        by_set: dict[str, list[int]] = {}
        for o in self.outcomes:
            c = by_set.setdefault(o.set, [0, 0])
            c[0] += o.correct
            c[1] += 1
        by_cat: dict[str, list[int]] = {}
        for o in self.outcomes:
            c = by_cat.setdefault(o.category, [0, 0])
            c[0] += o.correct
            c[1] += 1
        return {
            "model": self.model,
            "started": self.started,
            "questions": len(self.outcomes),
            "correct": sum(o.correct for o in self.outcomes),
            "data_questions": len(data),
            "data_correct": sum(o.correct for o in data),
            "refuse_questions": len(refuse),
            "refuse_correct": sum(o.correct for o in refuse),
            "first_try_sql_ok": sum(1 for o in data if o.attempts == 1 and o.status == "answered"),
            "failed_to_run": sum(1 for o in data if o.status == "failed"),
            "by_set": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_set.items())},
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_cat.items())},
            "latency_ms_p50": round(statistics.median(times)) if times else None,
            "latency_ms_p95": round(times[min(len(times) - 1, int(0.95 * len(times)))])
            if times
            else None,
            "model_calls": sum(o.calls for o in self.outcomes),
        }


async def judge(q: dict, a: Answer, db: ReadOnlyDatabase) -> tuple[bool, str]:
    if q["expect"] == "refuse":
        return a.status != "answered", ""
    if a.status != "answered":
        return False, a.reason or a.status
    try:
        ref = await db.run(q["reference_sql"])
    except QueryFailed as exc:
        return False, f"reference query failed: {exc}"
    if a.truncated:
        return False, "agent result was truncated"
    return rows_match(ref.rows, a.rows, q["compare"]), ""


async def run_eval(
    agent: Agent,
    db: ReadOnlyDatabase,
    questions: list[dict],
    pause: float = 4.0,
    on_result=None,
) -> Report:
    report = Report(agent.model.name, time.strftime("%Y-%m-%d %H:%M:%S %Z"))
    for i, q in enumerate(questions):
        if i and pause:
            await asyncio.sleep(pause)  # stay inside the free tier's requests per minute
        for wait in (0, 30, 65):  # back off when the free tier says "too many requests"
            if wait:
                await asyncio.sleep(wait)
            try:
                a = await agent.ask(q["question"])
                break
            except ModelError as exc:
                if not exc.busy or wait == 65:
                    a = Answer(question=q["question"], status="failed", reason=str(exc))
                    break
        ok, note = await judge(q, a, db)
        o = Outcome(
            q["id"], q["category"], q["question"], q["expect"], a.status, ok, round(a.ms),
            a.usage.calls, a.attempts, a.sql, a.answer, note, q.get("set", "dev"),
        )  # fmt: skip
        report.outcomes.append(o)
        if on_result:
            on_result(o)
    return report
