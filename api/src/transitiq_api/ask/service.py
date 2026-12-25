"""Limits, cache and logging around the agent (D-040).

Three limits keep Ask TransitIQ inside the model's free tier:
  per caller   a few questions a minute and a daily allowance (the web app passes a hashed
               user or browser id; direct API callers are limited per key or IP)
  everyone     a daily budget of model-answered questions, counted per Pacific-time day
               because that is when Gemini's free quota resets
Identical questions are answered from a six-hour cache without calling the model at all.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from transitiq_api.ask.agent import Agent, Answer, clean_question
from transitiq_api.ask.model import ModelError
from transitiq_api.ratelimit import RateLimiter

log = logging.getLogger(__name__)
PACIFIC = ZoneInfo("America/Los_Angeles")
CACHE_TTL = 6 * 3600.0
CACHE_MAX = 500

EXAMPLES = [
    "Which subway line had the best on-time rate on weekdays?",
    "How does the Green Line D branch do in the morning rush compared with midday?",
    "What is the average wait at Park Street on weekday evenings?",
    "Which stations have the longest weekday waits at 8 am?",
    "Which line bunches the most during the evening rush?",
    "On which days did the Red Line have the most bunching?",
]


class AskRefused(Exception):
    def __init__(self, status: int, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.retry_after = retry_after


def cache_key(question: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", question.lower()).strip()


class AskService:
    def __init__(
        self,
        agent: Agent | None,
        disabled: str | None,
        per_minute: int = 3,
        per_day: int = 20,
        daily_budget: int = 150,
        db=None,
        clock=time.monotonic,
        today=lambda: datetime.now(PACIFIC).date().isoformat(),
    ):
        self.agent = agent
        self.disabled = None if agent is not None else (disabled or "not configured")
        self.per_minute = per_minute
        self.per_day = per_day
        self.daily_budget = daily_budget
        self.db = db
        self.clock = clock
        self.today = today
        self.minute = RateLimiter(60.0, clock)
        self.day = RateLimiter(86400.0, clock)
        self._answers: dict[str, tuple[float, Answer]] = {}
        self._budget: tuple[str, int] | None = None

    @property
    def model(self) -> str | None:
        return self.agent.model.name if self.agent else None

    def remaining(self, client: str) -> int:
        return self.day.remaining(client, self.per_day)

    async def budget_used(self) -> int:
        day = self.today()
        if self._budget is None or self._budget[0] != day:
            used = 0
            if self.db is not None:  # survive restarts: count today's model-answered questions
                try:
                    start = datetime.fromisoformat(day).replace(tzinfo=PACIFIC)
                    row = await self.db.fetch_one(
                        "SELECT count(*) AS n FROM api.ask_log WHERE ts >= %s AND model_calls > 0",
                        (start,),
                    )
                    used = int(row["n"]) if row else 0
                except Exception as exc:
                    log.debug("ask budget lookup failed: %s", exc)
            self._budget = (day, used)
        return self._budget[1]

    def _cached(self, key: str) -> Answer | None:
        item = self._answers.get(key)
        if item and self.clock() - item[0] < CACHE_TTL:
            return item[1]
        return None

    def _remember(self, key: str, answer: Answer) -> None:
        if len(self._answers) >= CACHE_MAX:
            oldest = min(self._answers, key=lambda k: self._answers[k][0])
            del self._answers[oldest]
        self._answers[key] = (self.clock(), answer)

    async def ask(self, client: str, question: str) -> tuple[Answer, bool]:
        """(answer, cached). Raises AskRefused for limits and an unavailable model."""
        if self.agent is None:
            raise AskRefused(503, f"Ask TransitIQ is not available here: {self.disabled}")
        q = clean_question(question)
        key = cache_key(q)
        hit = self._cached(key)
        if hit is not None:
            await self._log(hit, cached=True)
            return hit, True
        ok, _, retry = self.minute.check(client, self.per_minute)
        if not ok:
            raise AskRefused(429, "One moment: that's a lot of questions in a minute.", retry)
        ok, _, retry = self.day.check(client, self.per_day)
        if not ok:
            self.minute.undo(client)
            raise AskRefused(
                429, f"You've asked {self.per_day} questions today; please come back tomorrow.",
                retry,
            )  # fmt: skip
        if await self.budget_used() >= self.daily_budget:
            self.minute.undo(client)
            self.day.undo(client)
            raise AskRefused(
                503, "Ask TransitIQ has used today's free AI quota; please try again tomorrow."
            )
        try:
            answer = await self.agent.ask(q)
        except ModelError as exc:
            self.day.undo(client)  # the model never answered: don't charge the asker
            if exc.busy:
                raise AskRefused(
                    503, "The AI model is busy right now; please try again in a minute.",
                    int(exc.retry_after or 60),
                ) from exc  # fmt: skip
            log.warning("ask model error: %s", exc)
            raise AskRefused(503, "The AI model could not be reached; please try later.") from exc
        if answer.usage.calls and self._budget is not None:
            self._budget = (self._budget[0], self._budget[1] + 1)
        if answer.status in ("answered", "out_of_scope"):
            self._remember(key, answer)
        await self._log(answer, cached=False)
        return answer, False

    async def _log(self, a: Answer, cached: bool) -> None:
        if self.db is None:
            return
        try:
            await self.db.execute(
                "INSERT INTO api.ask_log (status, cached, duration_ms, model, model_calls, "
                "prompt_tokens, completion_tokens) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    a.status,
                    cached,
                    0.0 if cached else a.ms,
                    a.model,
                    0 if cached else a.usage.calls,
                    0 if cached else a.usage.prompt_tokens,
                    0 if cached else a.usage.completion_tokens,
                ),
            )
        except Exception as exc:  # logging must never break an answer
            log.debug("ask log failed: %s", exc)
