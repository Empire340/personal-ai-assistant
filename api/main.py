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

from fastapi import Depends, FastAPI, Header, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import core  # noqa: E402

# API docs/schema are OFF by default: OpenAPI would publicly enumerate
# admin routes and request schemas. Local dev only: PA_ENABLE_API_DOCS=1.
_docs = os.environ.get("PA_ENABLE_API_DOCS") == "1"
app = FastAPI(title="Personal AI Assistant API", version="0.1.0",
              docs_url="/docs" if _docs else None,
              redoc_url="/redoc" if _docs else None,
              openapi_url="/openapi.json" if _docs else None)

_origins = [o.strip() for o in os.environ.get(
    "PA_CORS_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=_origins, allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Voice-Id"])


@app.exception_handler(core.ApiError)
async def api_error_handler(_, exc: core.ApiError):
    content = {"detail": exc.detail}
    if getattr(exc, "public_code", None):
        content["code"] = exc.public_code
    return JSONResponse(status_code=exc.status, content=content)


@app.exception_handler(core.SupabaseStoreError)
async def supabase_store_error_handler(_, exc: core.SupabaseStoreError):
    # Sanitized already (no bodies/tokens); cloud store unavailable.
    return JSONResponse(status_code=503, content={"detail": str(exc)})


class Credentials(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class EmailOriginRequest(BaseModel):
    email: str
    origin: str = ""


class ResetPasswordRequest(BaseModel):
    access_token: str
    password: str


class ChatRequest(BaseModel):
    message: str


async def current_user(authorization: str = Header(default="")) -> dict:
    # Async dependency: verification (blocking HTTP) runs in the
    # threadpool, then the verified token is bound in THIS request
    # context so sync endpoints (threadpool, copied context) and
    # assistant_for() can read it. A sync dependency set() was lost
    # between threads -> live 503 on cloud routes despite /me 200.
    from starlette.concurrency import run_in_threadpool
    token = authorization[7:].strip() if authorization.lower().startswith(
        "bearer ") else ""
    user = await run_in_threadpool(core.verify_token, token)
    core.bind_request_token(token)
    return user


@app.get("/health")
def health():
    return core.health()


@app.get("/health/backend-evidence")
def health_backend_evidence():
    """Public, credential-free evidence of configured data backends."""
    return core.backend_evidence()


@app.get("/auth/google-url")
def google_url(origin: str = ""):
    """Google sign-up/sign-in start URL (Supabase OAuth).

    `origin` must exactly match a PA_CORS_ORIGINS entry; the callback
    is always that origin + /sign-in. No open redirect.
    """
    return core.google_auth_url(origin)


@app.post("/auth/sign-in")
def sign_in(body: Credentials):
    return core.sign_in(body.email, body.password)


@app.post("/auth/sign-up")
def sign_up(body: Credentials):
    return core.sign_up(body.email, body.password)


@app.post("/auth/refresh")
def refresh(body: RefreshRequest):
    return core.refresh(body.refresh_token)


@app.post("/auth/forgot-password")
def forgot_password(body: EmailOriginRequest):
    return core.forgot_password(body.email, body.origin)


@app.post("/auth/resend-confirmation")
def resend_confirmation(body: EmailOriginRequest):
    return core.resend_confirmation(body.email, body.origin)


@app.post("/auth/reset-password")
def reset_password(body: ResetPasswordRequest):
    return core.reset_password(body.access_token, body.password)


@app.get("/me")
def me(user: dict = Depends(current_user)):
    return {**user, "is_admin": core.is_admin_user(user)}


@app.post("/chat")
def chat(body: ChatRequest, user: dict = Depends(current_user)):
    return core.chat(user["id"], body.message)


@app.post("/chat/stream")
def chat_stream(body: ChatRequest, user: dict = Depends(current_user)):
    """SSE chat: auth + validation happen before streaming starts, so
    401/422 are normal HTTP errors. Then `event: delta` previews
    ({"text": ...}, tags stripped), a final `event: done`
    ({"reply", "provider", "recalled"} — authoritative, replace the
    preview with it), or `event: error` ({"detail"})."""
    import json as _json
    events = core.chat_stream(user["id"], body.message)

    def sse():
        for event in events:
            kind = event.pop("type")
            yield f"event: {kind}\ndata: {_json.dumps(event)}\n\n"

    return StreamingResponse(
        sse(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache",
                 "X-Accel-Buffering": "no"})


@app.get("/conversations")
def conversations(limit: int = 1000, user: dict = Depends(current_user)):
    return core.conversations(user["id"], limit=max(1, min(limit, 10000)))


@app.delete("/conversations/{message_id}")
def delete_conversation(message_id: int, user: dict = Depends(current_user)):
    # Only the signed-in user can delete his own history.
    return core.delete_conversation_message(user["id"], message_id)


@app.delete("/conversations")
def clear_conversations(user: dict = Depends(current_user)):
    return core.clear_conversations(user["id"])


@app.get("/memories")
def memories(user: dict = Depends(current_user)):
    return core.memories(user["id"])


class VoiceRequest(BaseModel):
    text: str
    reference_id: str | None = None
    # Musk flow: preview=true returns ONLY the mp3 preview + voice_id.
    # After listening, download/share fetches only the chosen format
    # from GET /voice/formats/{voice_id}?format=ogg|opus|m4a|mp3.
    # format=<one> converts only that format; neither flag keeps the
    # legacy all-formats response.
    preview: bool = False
    format: str | None = None
    # Pacing for this note only: 0.5 (slower) .. 2.0 (faster).
    speed: float | None = None
    # Pitch for this note only, -3 (calmer) .. +3 (higher).
    pitch: float | None = None
    # Generation pace & tone: -3 calm/gentle/slow .. +3 fast/fluent.
    pace: float | None = None
    # Voice adjustments (validated in core): volume_db, latency,
    # mp3_bitrate, sample_rate, normalize, language.
    adjustments: dict | None = None
    # "live" = live chat: Gemini TTS primary, Aura/Groq alongside,
    # Fish staggered. Omitted/"studio" = Fish exact voice only.
    mode: str | None = None


class ImageRequest(BaseModel):
    prompt: str
    size: str = "square"  # square | portrait | landscape


class ImageBackgroundRequest(BaseModel):
    prompt: str  # the new background
    image_base64: str  # JPG/PNG/WebP, 8 MB max decoded


class ReplyRequest(BaseModel):
    incoming: str
    tone: str = "Like me"


@app.post("/voice")
def voice(body: VoiceRequest, user: dict = Depends(current_user)):
    return core.voice(user["id"], body.text, body.reference_id,
                      preview=body.preview, format=body.format,
                      speed=body.speed, pitch=body.pitch, pace=body.pace,
                      adjustments=body.adjustments, mode=body.mode)



@app.post("/voice/preview-stream")
def voice_preview_stream(body: VoiceRequest,
                         user: dict = Depends(current_user)):
    """Streaming MP3 preview: first chunk plays while the rest of a
    long note is still generating. X-Voice-Id identifies the cached
    full note for later format/share requests."""
    voice_id, chunks = core.voice_preview_stream(
        user["id"], body.text, body.reference_id,
        speed=body.speed, pitch=body.pitch, pace=body.pace,
        adjustments=body.adjustments)
    return StreamingResponse(
        chunks, media_type="audio/mpeg",
        headers={"Cache-Control": "no-store", "X-Voice-Id": voice_id,
                 "X-Accel-Buffering": "no"})

@app.get("/voice/formats/{voice_id}")
def voice_formats(voice_id: str, format: str | None = None,
                  user: dict = Depends(current_user)):
    # ?format=ogg converts only that chosen format (preview-first flow).
    return core.voice_formats_for(user["id"], voice_id, format=format)


@app.get("/voices/search")
def voices_search(q: str = "", page_size: int = 20,
                  user: dict = Depends(current_user)):
    """Fish public Voice Library search (signed-in, voice-gated)."""
    return core.voices_search(user["id"], q, page_size)


@app.post("/voices/clone", status_code=201)
async def voices_clone(request: Request,
                       user: dict = Depends(current_user)):
    """Clone a voice from an uploaded sample (multipart: name,
    consent, audio file, optional transcript/description). Owner
    (admin) only — core.voice_clone enforces it — because the model
    is created private in the owner's Fish workspace. Parsed in core
    (stdlib) so no python-multipart dependency is needed."""
    # Audio samples cap at 15 MB in core; a video whose audio the
    # browser could not extract (iPhone Safari + .mov) may upload
    # up to 64 MB for server-side extraction. Read bounded either
    # way so an oversize/chunked body cannot fill memory.
    cap = core.CLONE_VIDEO_MAX_BYTES + 1024 * 1024
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > cap:
        raise core.ApiError(413, "Voice sample is too large "
                                 "(15 MB audio / 64 MB video "
                                 "maximum).")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > cap:
            raise core.ApiError(413, "Voice sample is too large "
                                     "(15 MB audio / 64 MB video "
                                     "maximum).")
        chunks.append(chunk)
    body = b"".join(chunks)
    return core.voice_clone_multipart(
        user, body, request.headers.get("content-type", ""))


@app.post("/voice/tags")
def voice_tags(body: VoiceRequest, user: dict = Depends(current_user)):
    return core.voice_tags(user["id"], body.text, pace=body.pace)


@app.post("/voice/discord")
async def voice_discord(request: Request,
                        user: dict = Depends(current_user)):
    """Send a generated voice note directly to a Discord channel
    ID as a native voice message, via the server-side
    DISCORD_BOT_TOKEN (never sent to the client). Multipart:
    channel_id, duration_secs, waveform, audio file. Signed-in
    only; core also gates tool.voice_generate."""
    cap = core.DISCORD_VOICE_MAX_BYTES + 1024 * 1024
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > cap:
        raise core.ApiError(413, "That voice note is too large "
                                 "for Discord (25 MB maximum).")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > cap:
            raise core.ApiError(413, "That voice note is too "
                                     "large for Discord "
                                     "(25 MB maximum).")
        chunks.append(chunk)
    return core.discord_send_voice_multipart(
        user["id"], b"".join(chunks),
        request.headers.get("content-type", ""))


@app.post("/image")
def image(body: ImageRequest, user: dict = Depends(current_user)):
    """Image Studio: signed-in, gated tool.image_generate in core.
    Returns {image_base64, content_type, provider, size, cached};
    503 until PA_IMAGE_ENABLED=1 + Cloudflare secrets on the host."""
    return core.image(user["id"], body.prompt, body.size)


@app.post("/image/background")
def image_background(body: ImageBackgroundRequest,
                     user: dict = Depends(current_user)):
    """Change only the background of an uploaded photo (FLUX.2 Klein
    reference editing); signed-in, gated tool.image_generate in core."""
    return core.image_background(user["id"], body.prompt,
                                 body.image_base64)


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


class TranscribeRequest(BaseModel):
    audio_base64: str
    mime_type: str


@app.post("/transcribe")
def transcribe(body: TranscribeRequest, user: dict = Depends(current_user)):
    """Live-voice speech-to-text: recorded clip -> {transcript, provider}.

    Cloudflare Whisper primary, Gemini fallback (core.transcribe).
    Signed-in only, same verified-token auth as /chat and /voice-chat.
    """
    return core.transcribe(user["id"], body.audio_base64, body.mime_type)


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

# --- Own-user settings/permissions (non-admin, verified uid only) ---
class SettingsRequest(BaseModel):
    settings: dict

@app.get("/settings")
def get_settings(user: dict = Depends(current_user)):
    return core.user_get_settings(user)

@app.put("/settings")
def put_settings(body: SettingsRequest, user: dict = Depends(current_user)):
    return core.user_update_settings(user, body.settings)

@app.get("/permissions/rules")
def perm_rules(user: dict = Depends(current_user)):
    return core.user_list_rules(user)

@app.post("/permissions/rules", status_code=201)
def perm_create_rule(body: RuleRequest, user: dict = Depends(current_user)):
    return core.user_create_rule(user, body.model_dump())

@app.put("/permissions/rules/settings")
def perm_rule_settings(body: RuleSettingsRequest, user: dict = Depends(current_user)):
    return core.user_update_rule_settings(user, body.model_dump(exclude_unset=True))

@app.get("/permissions/rules/history")
def perm_rules_history(user: dict = Depends(current_user)):
    return core.user_rules_history(user)

@app.post("/permissions/rules/rollback")
def perm_rules_rollback(body: RollbackRequest, user: dict = Depends(current_user)):
    return core.user_rules_rollback(user, body.version)

@app.patch("/permissions/rules/{rule_id}")
def perm_update_rule(rule_id: str, body: RuleUpdateRequest, user: dict = Depends(current_user)):
    return core.user_update_rule(user, rule_id, body.model_dump(exclude_unset=True))

@app.post("/permissions/rules/{rule_id}/enable")
def perm_enable_rule(rule_id: str, user: dict = Depends(current_user)):
    return core.user_set_rule_enabled(user, rule_id, True)

@app.post("/permissions/rules/{rule_id}/disable")
def perm_disable_rule(rule_id: str, user: dict = Depends(current_user)):
    return core.user_set_rule_enabled(user, rule_id, False)

@app.delete("/permissions/rules/{rule_id}")
def perm_delete_rule(rule_id: str, user: dict = Depends(current_user)):
    return core.user_delete_rule(user, rule_id)

@app.get("/permissions/approvals")
def perm_approvals(status: str | None = None, user: dict = Depends(current_user)):
    return core.user_list_approvals(user, status)

@app.post("/permissions/approvals/{approval_id}/approve")
def perm_approve(approval_id: str, body: ApprovalDecisionRequest | None = None, user: dict = Depends(current_user)):
    return core.user_decide_approval(user, approval_id, True, body.reason if body else "")

@app.post("/permissions/approvals/{approval_id}/deny")
def perm_deny(approval_id: str, body: ApprovalDecisionRequest | None = None, user: dict = Depends(current_user)):
    return core.user_decide_approval(user, approval_id, False, body.reason if body else "")

