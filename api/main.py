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
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization",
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
    return {**user, "is_admin": core.is_admin_user(user)}


@app.post("/chat")
def chat(body: ChatRequest, user: dict = Depends(current_user)):
    return core.chat(user["id"], body.message)


@app.get("/conversations")
def conversations(user: dict = Depends(current_user)):
    return core.conversations(user["id"])


@app.get("/memories")
def memories(user: dict = Depends(current_user)):
    return core.memories(user["id"])


class VoiceRequest(BaseModel):
    text: str
    reference_id: str | None = None


class ReplyRequest(BaseModel):
    incoming: str
    tone: str = "Like me"


@app.post("/voice")
def voice(body: VoiceRequest, user: dict = Depends(current_user)):
    return core.voice(user["id"], body.text, body.reference_id)


@app.post("/voice/tags")
def voice_tags(body: VoiceRequest, user: dict = Depends(current_user)):
    return core.voice_tags(user["id"], body.text)


@app.post("/reply")
def reply(body: ReplyRequest, user: dict = Depends(current_user)):
    return core.reply(user["id"], body.incoming, body.tone)


class VoiceChatRequest(BaseModel):
    transcript: str | None = None
    text: str | None = None  # alias for transcript
    audio_base64: str | None = None
    reference_id: str | None = None


@app.post("/voice-chat")
def voice_chat(body: VoiceChatRequest, user: dict = Depends(current_user)):
    return core.voice_chat(user["id"], body.transcript or body.text,
                           body.audio_base64, body.reference_id)


# --- Owner Control / Admin API -------------------------------------------
# Every /admin/* route depends on current_user (verified Supabase token)
# and core.require_admin() inside each core.admin_* call: the token's
# email must match ADMIN_EMAIL (default muskbillboard@gmail.com), else
# 403. Identity never comes from request bodies/query fields.

class TeachRequest(BaseModel):
    text: str
    kind: str = "fact"


class MemoryUpdateRequest(BaseModel):
    text: str | None = None
    kind: str | None = None


class RuleRequest(BaseModel):
    action_pattern: str
    effect: str = "deny"  # allow | deny | require_approval
    enabled: bool = True
    description: str = ""
    priority: int = 0
    metadata: dict = {}
    approval_ttl_seconds: int | None = None


class RuleUpdateRequest(BaseModel):
    action_pattern: str | None = None
    effect: str | None = None
    enabled: bool | None = None
    description: str | None = None
    priority: int | None = None
    metadata: dict | None = None
    approval_ttl_seconds: int | None = None


class RuleSettingsRequest(BaseModel):
    approval_ttl_seconds: int | None = None
    require_approval_for_sensitive: bool | None = None


class RollbackRequest(BaseModel):
    version: int


class ApprovalDecisionRequest(BaseModel):
    reason: str = ""


class AdminConfigRequest(BaseModel):
    personality: dict | None = None
    intelligence: dict | None = None

    def as_dict(self) -> dict:
        return self.model_dump(exclude_none=True)


@app.get("/admin/me")
def admin_me(user: dict = Depends(current_user)):
    return core.admin_status(user)


@app.get("/admin/status")
def admin_status(user: dict = Depends(current_user)):
    return core.admin_status(user)


@app.post("/admin/teach")
def admin_teach(body: TeachRequest, user: dict = Depends(current_user)):
    return core.admin_teach(user, body.text, body.kind)


@app.get("/admin/memories")
def admin_memories(status: str = "active",
                   user: dict = Depends(current_user)):
    return core.admin_list_memories(user, status)


@app.post("/admin/memories")
def admin_add_memory(body: TeachRequest,
                     user: dict = Depends(current_user)):
    return core.admin_teach(user, body.text, body.kind)


@app.patch("/admin/memories/{memory_id}")
def admin_update_memory(memory_id: int, body: MemoryUpdateRequest,
                        user: dict = Depends(current_user)):
    changes = body.model_dump(exclude_unset=True)
    return core.admin_update_memory(user, memory_id, **changes)


@app.delete("/admin/memories/{memory_id}")
def admin_delete_memory(memory_id: int, permanent: bool = False,
                        user: dict = Depends(current_user)):
    return core.admin_delete_memory(user, memory_id, permanent)


@app.get("/admin/rules")
def admin_rules(user: dict = Depends(current_user)):
    return core.admin_list_rules(user)


@app.post("/admin/rules", status_code=201)
def admin_create_rule(body: RuleRequest,
                      user: dict = Depends(current_user)):
    return core.admin_create_rule(user, body.model_dump())


@app.patch("/admin/rules/{rule_id}")
def admin_update_rule(rule_id: str, body: RuleUpdateRequest,
                      user: dict = Depends(current_user)):
    return core.admin_update_rule(
        user, rule_id, body.model_dump(exclude_unset=True))


@app.post("/admin/rules/{rule_id}/enable")
def admin_enable_rule(rule_id: str, user: dict = Depends(current_user)):
    return core.admin_set_rule_enabled(user, rule_id, True)


@app.post("/admin/rules/{rule_id}/disable")
def admin_disable_rule(rule_id: str, user: dict = Depends(current_user)):
    return core.admin_set_rule_enabled(user, rule_id, False)


@app.delete("/admin/rules/{rule_id}")
def admin_delete_rule(rule_id: str, user: dict = Depends(current_user)):
    return core.admin_delete_rule(user, rule_id)


@app.put("/admin/rules/settings")
def admin_rule_settings(body: RuleSettingsRequest,
                        user: dict = Depends(current_user)):
    return core.admin_update_rule_settings(
        user, body.model_dump(exclude_unset=True))


@app.get("/admin/rules/history")
def admin_rules_history(user: dict = Depends(current_user)):
    return core.admin_rules_history(user)


@app.post("/admin/rules/rollback")
def admin_rules_rollback(body: RollbackRequest,
                         user: dict = Depends(current_user)):
    return core.admin_rules_rollback(user, body.version)


@app.get("/admin/approvals")
def admin_approvals(status: str | None = None,
                    user: dict = Depends(current_user)):
    return core.admin_list_approvals(user, status)


@app.post("/admin/approvals/{approval_id}/approve")
def admin_approve(approval_id: str, body: ApprovalDecisionRequest | None = None,
                  user: dict = Depends(current_user)):
    return core.admin_decide_approval(user, approval_id, True, body.reason if body else "")


@app.post("/admin/approvals/{approval_id}/deny")
def admin_deny(approval_id: str, body: ApprovalDecisionRequest | None = None,
               user: dict = Depends(current_user)):
    return core.admin_decide_approval(user, approval_id, False, body.reason if body else "")


@app.get("/admin/config")
def admin_get_config(user: dict = Depends(current_user)):
    return core.admin_get_config(user)


@app.put("/admin/config")
def admin_put_config(body: AdminConfigRequest,
                     user: dict = Depends(current_user)):
    return core.admin_update_config(user, body.as_dict(), partial=False)


@app.patch("/admin/config")
def admin_patch_config(body: AdminConfigRequest,
                       user: dict = Depends(current_user)):
    return core.admin_update_config(user, body.as_dict(), partial=True)
