"""HTTP endpoint the experiments SDK calls: one session, one turn per request."""

from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .model import build_agent

app = FastAPI()
SESSIONS: dict[str, dict] = {}


class InvokeRequest(BaseModel):
    prompt: str
    sessionId: str


@lru_cache(maxsize=1)
def agent():
    return build_agent()


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/invoke")
def invoke(req: InvokeRequest) -> dict:
    session = SESSIONS.setdefault(
        req.sessionId, {"history": [], "verified": set(), "last_order": None}
    )
    session["history"].append({"role": "user", "text": req.prompt})
    try:
        text = agent().respond(session["history"], session)
    except Exception as exc:  # surface the failure as a case error, not a 200 with a blank answer
        raise HTTPException(status_code=502, detail=f"{type(exc).__name__}: {exc}") from exc
    session["history"].append({"role": "assistant", "text": text})
    return {"result": text}
