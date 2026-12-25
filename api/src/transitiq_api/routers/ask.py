"""Ask TransitIQ (D-040): a plain-English question about the public reliability data.

POST /v1/ask          {"question": "..."} -> answer, the SQL it ran, and the rows
GET  /v1/ask/status   whether Ask is available, the model, your remaining questions today

Only the question and the public gold schema reach the model. A trusted caller (the web app,
with its API key) may pass X-Ask-Client, an opaque hashed id, so each of its users gets their
own daily allowance; for everyone else the allowance is per key or IP.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from transitiq_api.ask.agent import BadQuestion
from transitiq_api.ask.service import EXAMPLES, AskRefused
from transitiq_api.deps import client, state
from transitiq_api.security import Client

router = APIRouter(prefix="/v1/ask", tags=["ask"])
CLIENT_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=600)


def asker(who: Client, x_ask_client: str | None) -> str:
    if who.keyed and x_ask_client and CLIENT_ID.match(x_ask_client):
        return f"{who.id}/{x_ask_client}"
    return who.id


@router.get("/status")
async def status(
    request: Request,
    who: Client = Depends(client),
    x_ask_client: str | None = Header(None),
) -> dict:
    svc = state(request).ask
    return {
        "enabled": svc.agent is not None,
        "reason": svc.disabled,
        "model": svc.model,
        "per_day": svc.per_day,
        "remaining_today": svc.remaining(asker(who, x_ask_client)),
        "examples": EXAMPLES,
    }


@router.post("")
async def ask(
    body: AskBody,
    request: Request,
    who: Client = Depends(client),
    x_ask_client: str | None = Header(None),
) -> dict:
    svc = state(request).ask
    me = asker(who, x_ask_client)
    try:
        answer, cached = await svc.ask(me, body.question)
    except BadQuestion as exc:
        raise HTTPException(422, str(exc)) from exc
    except AskRefused as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        raise HTTPException(exc.status, exc.message, headers=headers) from exc
    out = answer.to_json()
    out["cached"] = cached
    out["remaining_today"] = svc.remaining(me)
    return out
