"""Question -> SQL -> rows -> a short answer (D-040).

At most three model calls per question: write the SQL, fix it once if the check or Postgres
rejects it, then phrase the answer from the rows. The answer is always shown together with
the SQL and the rows, so a reader can check it.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field

from transitiq_api.ask.catalog import ANSWER_PROMPT, sql_prompt
from transitiq_api.ask.model import ChatModel, Usage
from transitiq_api.ask.readonly import QueryFailed, QueryResult, ReadOnlyDatabase
from transitiq_api.ask.sqlcheck import UnsafeSql, check_sql

MAX_QUESTION = 300
ROWS_FOR_ANSWER = 30
COVERAGE_TTL = 3600.0


class BadQuestion(ValueError):
    pass


def clean_question(text: str) -> str:
    """One line of printable text, 3-300 characters."""
    q = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in (text or ""))
    q = re.sub(r"\s+", " ", q).strip()
    if len(q) < 3:
        raise BadQuestion("Please type a question.")
    if len(q) > MAX_QUESTION:
        raise BadQuestion(f"Please keep the question under {MAX_QUESTION} characters.")
    return q


def parse_reply(text: str) -> dict:
    """The model's JSON object; tolerant of code fences and text around it."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.IGNORECASE)
    try:
        value = json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, flags=re.DOTALL)
        if not m:
            raise ValueError("reply was not JSON") from None
        value = json.loads(m.group(0))
    if not isinstance(value, dict) or "sql" not in value:
        raise ValueError('reply JSON had no "sql" key')
    return value


def plain(text: str) -> str:
    """The answer as plain text, whatever markup the model added anyway."""
    t = re.sub(r"\$([^$\n]{1,40})\$", r"\1", text or "")  # $136.2$ -> 136.2
    t = re.sub(r"\*\*([^*]+)\*\*|__([^_]+)__", lambda m: m.group(1) or m.group(2), t)
    t = t.replace("`", "")
    t = re.sub(r"^\s*[-*•]\s+", "", t, flags=re.MULTILINE)
    return re.sub(r"[ \t]+", " ", t).strip()


def result_text(result: QueryResult, limit: int = ROWS_FOR_ANSWER) -> str:
    def cell(v) -> str:
        if isinstance(v, float):
            return f"{v:.4g}" if abs(v) < 1e6 else f"{v:.0f}"
        return "" if v is None else str(v)

    lines = [" | ".join(result.columns)]
    lines += [" | ".join(cell(v) for v in row) for row in result.rows[:limit]]
    more = len(result.rows) - limit
    if more > 0 or result.truncated:
        lines.append(f"(... {max(more, 0)} more rows not shown)")
    return "\n".join(lines)


@dataclass
class Answer:
    question: str
    status: str  # answered | out_of_scope | failed
    answer: str = ""
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    truncated: bool = False
    reason: str | None = None
    model: str = ""
    ms: float = 0.0
    attempts: int = 0
    usage: Usage = field(default_factory=Usage)

    def to_json(self) -> dict:
        d = asdict(self)
        d["usage"] = asdict(self.usage)
        d["ms"] = round(self.ms, 1)
        return d


class Agent:
    def __init__(self, model: ChatModel, db: ReadOnlyDatabase, clock=time.monotonic):
        self.model = model
        self.db = db
        self.clock = clock
        self._prompt: tuple[float, str] | None = None

    async def system_prompt(self) -> str:
        now = self.clock()
        if self._prompt is None or now - self._prompt[0] > COVERAGE_TTL:
            self._prompt = (now, sql_prompt(await self.db.coverage()))
        return self._prompt[1]

    async def write_sql(self, question: str) -> tuple[dict, Usage]:
        """Only the SQL step (used by the evaluation to score SQL without phrasing)."""
        reply = await self.model.complete(await self.system_prompt(), f"Question: {question}", True)
        return parse_reply(reply.text), reply.usage

    async def ask(self, question: str) -> Answer:
        started = time.perf_counter()
        out = Answer(question=question, status="failed", model=self.model.name)
        system = await self.system_prompt()
        user = f"Question: {question}"
        error: str | None = None
        result: QueryResult | None = None
        for attempt in (1, 2):
            out.attempts = attempt
            prompt = user
            if error is not None:
                prompt = (
                    f"{user}\n\nYour previous SQL:\n{out.sql}\n\nwas rejected: {error}\n"
                    "Reply with corrected JSON."
                )
            reply = await self.model.complete(system, prompt, json=True)
            out.usage.add(reply.usage)
            try:
                parsed = parse_reply(reply.text)
            except ValueError as exc:
                error = str(exc)
                continue
            if not parsed.get("sql"):
                out.status = "out_of_scope"
                out.reason = str(parsed.get("reason") or "That isn't in TransitIQ's data.")[:300]
                out.answer = out.reason
                out.ms = (time.perf_counter() - started) * 1000
                return out
            out.sql = str(parsed["sql"]).strip()
            try:
                safe = check_sql(out.sql)
                result = await self.db.run(safe)
                out.sql = safe
                break
            except (UnsafeSql, QueryFailed) as exc:
                error = str(exc)
        if result is None:
            out.reason = error
            out.answer = "Sorry, I couldn't turn that into a query that works on TransitIQ's data."
            out.ms = (time.perf_counter() - started) * 1000
            return out
        out.columns, out.rows, out.truncated = result.columns, result.rows, result.truncated
        reply = await self.model.complete(
            ANSWER_PROMPT,
            f"Question: {question}\n\nQuery result ({len(result.rows)} rows):\n"
            f"{result_text(result)}",
        )
        out.usage.add(reply.usage)
        out.answer = plain(reply.text)[:1200] or "The query ran; see the table below."
        out.status = "answered"
        out.ms = (time.perf_counter() - started) * 1000
        return out
