"""HTTP endpoint the experiments SDK calls: one session, one turn per request."""

from __future__ import annotations

import os
from functools import lru_cache

from fastapi import FastAPI, HTTPException
from opentelemetry import trace
from pydantic import BaseModel

from .model import build_agent
from .telemetry import SESSION_ID, instrument

instrument()

app = FastAPI()
SESSIONS: dict[str, dict] = {}


class InvokeRequest(BaseModel):
    prompt: str
    sessionId: str


@lru_cache(maxsize=1)
def shared_agent():
    return build_agent()


def agent_for(session: dict):
    if os.environ.get("AGENT_MODEL") == "strands":
        return session.setdefault("agent", build_agent(session))
    return shared_agent()


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/invoke")
def invoke(req: InvokeRequest) -> dict:
    span = trace.get_current_span()
    span.set_attribute("session.id", req.sessionId)
    session = SESSIONS.setdefault(
        req.sessionId, {"history": [], "verified": set(), "last_order": None}
    )
    session["history"].append({"role": "user", "text": req.prompt})
    token = SESSION_ID.set(req.sessionId)
    try:
        text = agent_for(session).respond(session["history"], session)
    except Exception as exc:  # surface the failure as a case error, not a 200 with a blank answer
        raise HTTPException(status_code=502, detail=f"{type(exc).__name__}: {exc}") from exc
    finally:
        SESSION_ID.reset(token)
    session["history"].append({"role": "assistant", "text": text})
    return {"result": text}
