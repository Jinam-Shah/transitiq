"""A chat model behind an OpenAI-compatible endpoint; by default Gemini Flash-Lite (D-040).

Gemini serves the OpenAI chat-completions format at
https://generativelanguage.googleapis.com/v1beta/openai/ with the API key as a Bearer token,
so no Google SDK is needed. Only the question and the public schema are sent; never a rider's
trips, settings or identity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import httpx

GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


class ModelError(RuntimeError):
    """The model could not answer (no key, quota, network); `busy` for rate limits."""

    def __init__(self, message: str, busy: bool = False, retry_after: float | None = None):
        super().__init__(message)
        self.busy = busy
        self.retry_after = retry_after


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def add(self, other: Usage) -> None:
        self.calls += other.calls
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens


@dataclass
class Reply:
    text: str
    usage: Usage = field(default_factory=Usage)


class ChatModel(Protocol):
    name: str

    async def complete(self, system: str, user: str, json: bool = False) -> Reply: ...


class OpenAICompatible:
    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str | None,
        model: str,
        base_url: str = GEMINI_OPENAI_URL,
        timeout: float = 30.0,
    ):
        self.http = http
        self.api_key = api_key
        self.name = model
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.timeout = timeout

    async def complete(self, system: str, user: str, json: bool = False) -> Reply:
        if not self.api_key:
            raise ModelError("GEMINI_API_KEY is not set")
        body: dict = {
            "model": self.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
        }
        if json:
            body["response_format"] = {"type": "json_object"}
        try:
            r = await self.http.post(
                self.url,
                json=body,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise ModelError(f"model request failed: {type(exc).__name__}") from exc
        if r.status_code == 429:
            retry = r.headers.get("retry-after")
            raise ModelError(
                "the AI model's free quota is used up for now",
                busy=True,
                retry_after=float(retry) if retry and retry.replace(".", "", 1).isdigit() else None,
            )
        if r.status_code >= 400:
            raise ModelError(f"model returned HTTP {r.status_code}", busy=r.status_code == 503)
        data = r.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError("model reply had no text") from exc
        u = data.get("usage") or {}
        return Reply(
            text=text,
            usage=Usage(1, int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)),
        )
