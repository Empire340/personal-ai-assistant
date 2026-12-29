"""Personal AI Assistant API (FastAPI) — Phase 1 interface rebuild.

Thin HTTP layer over api/core.py, which wraps the existing personal_ai
brain. Run: uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}
(from repo root) or uvicorn main:app inside api/.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import Depends, FastAPI, Header  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import core  # noqa: E402

app = FastAPI(title="Personal AI Assistant API", version="0.1.0")

_origins = [o.strip() for o in os.environ.get(
    "PA_CORS_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=_origins, allow_credentials=False,
    allow_methods=["GET", "POST"], allow_headers=["Authorization",
                                                  "Content-Type"])


@app.exception_handler(core.ApiError)
async def api_error_handler(_, exc: core.ApiError):
    return JSONResponse(status_code=exc.status,
                        content={"detail": exc.detail})


class Credentials(BaseModel):
    email: str
    password: str


class ChatRequest(BaseModel):
    message: str


def current_user(authorization: str = Header(default="")) -> dict:
    token = authorization[7:].strip() if authorization.lower().startswith(
        "bearer ") else ""
    return core.verify_token(token)


@app.get("/health")
def health():
    return core.health()


@app.post("/auth/sign-in")
def sign_in(body: Credentials):
    return core.sign_in(body.email, body.password)


@app.post("/auth/sign-up")
def sign_up(body: Credentials):
    return core.sign_up(body.email, body.password)


@app.get("/me")
def me(user: dict = Depends(current_user)):
    return user


@app.post("/chat")
def chat(body: ChatRequest, user: dict = Depends(current_user)):
    return core.chat(user["id"], body.message)


@app.get("/conversations")
def conversations(user: dict = Depends(current_user)):
    return core.conversations(user["id"])


@app.get("/memories")
def memories(user: dict = Depends(current_user)):
    return core.memories(user["id"])
