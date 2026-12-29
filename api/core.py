"""FastAPI backend core for Personal AI Assistant (Phase 1 interface rebuild).

Stdlib-only logic wrapping the existing personal_ai brain, so it can be
unit-tested without FastAPI installed. api/main.py is a thin HTTP layer.

Identity rule (unchanged from the Streamlit app): user_id comes only from a
verified Supabase token, never from client-supplied fields. Each user gets a
private SQLite file via Config.db_path_for_user, preserving per-user
isolation. Owner permissions are attached exactly as app.py does
(PermissionManager on the user's store); normal chat is never gated.
No additional restriction layer is added here.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from personal_ai import auth as pa_auth  # noqa: E402
from personal_ai.assistant import Assistant  # noqa: E402
from personal_ai.config import Config  # noqa: E402
from personal_ai.permissions import PermissionManager  # noqa: E402
from personal_ai.providers import get_provider  # noqa: E402
from personal_ai.store import Store  # noqa: E402


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def health() -> dict:
    config = Config.from_env()
    return {
        "status": "ok",
        "auth_configured": pa_auth.configured(),
        "provider": config.provider,
        "store_backend": config.store_backend,
    }


def _require_auth_configured() -> None:
    if not pa_auth.configured():
        raise ApiError(503, "Auth is not configured on the server "
                            "(SUPABASE_URL / SUPABASE_ANON_KEY missing).")


def _session_payload(res: dict) -> dict:
    uid = pa_auth.user_id_from_response(res)
    token = res.get("access_token") if isinstance(res, dict) else None
    if not uid or not token:
        # e.g. sign-up awaiting email confirmation: no session yet.
        raise ApiError(202, "Check your email to confirm your account, "
                            "then sign in.")
    user = res.get("user") or {}
    return {
        "access_token": token,
        "refresh_token": res.get("refresh_token", ""),
        "user": {"id": uid, "email": user.get("email", "")},
    }


def sign_in(email: str, password: str) -> dict:
    _require_auth_configured()
    if not email.strip() or not password:
        raise ApiError(422, "Email and password are required.")
    try:
        res = pa_auth.sign_in(email.strip(), password)
    except urllib.error.HTTPError:
        raise ApiError(401, "Sign-in failed. Check your email and password.")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.")
    return _session_payload(res)


def sign_up(email: str, password: str) -> dict:
    _require_auth_configured()
    if not email.strip() or not password:
        raise ApiError(422, "Email and password are required.")
    try:
        res = pa_auth.sign_up(email.strip(), password)
    except urllib.error.HTTPError as exc:
        detail = "Sign-up failed."
        try:
            body = json.loads(exc.read() or b"{}")
            detail = body.get("msg") or body.get("message") or detail
        except Exception:
            pass
        raise ApiError(400, detail)
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.")
    return _session_payload(res)


def verify_token(token: str) -> dict:
    """Verify a Supabase access token; return {id, email}. 401 otherwise."""
    _require_auth_configured()
    if not token:
        raise ApiError(401, "Sign in required.")
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_ANON_KEY", "")
    req = urllib.request.Request(
        url + "/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            user = json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError:
        raise ApiError(401, "Session expired or invalid. Sign in again.")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.")
    uid = str(user.get("id", ""))
    try:
        uid = str(UUID(uid))
    except (ValueError, TypeError, AttributeError):
        raise ApiError(401, "Session expired or invalid. Sign in again.")
    return {"id": uid, "email": user.get("email", "")}


def assistant_for(user_id: str) -> Assistant:
    """Assistant bound to one verified user, private store + owner rules."""
    config = Config.from_env()
    if config.store_backend == "supabase":
        # Phase 1 keeps SQLite default; Supabase store needs the session for
        # RLS and is Phase C. Fail clearly instead of silently mixing.
        raise ApiError(503, "PA_STORE_BACKEND=supabase is not wired in the "
                            "API yet (Phase C). Use sqlite.")
    store = Store(config.db_path_for_user(user_id))
    assistant = Assistant(store, provider=get_provider(config),
                          config=config, user_id=user_id)
    assistant.permissions = PermissionManager(store)
    return assistant


def chat(user_id: str, message: str) -> dict:
    if not message.strip():
        raise ApiError(422, "Message is required.")
    assistant = assistant_for(user_id)
    try:
        result = assistant.chat(message)
    finally:
        assistant.store.close()
    return {
        "reply": result.reply,
        "provider": result.provider,
        "recalled": [{"id": m.id, "text": m.text} for m in result.recalled],
    }


def conversations(user_id: str, limit: int = 100) -> dict:
    assistant = assistant_for(user_id)
    try:
        messages = assistant.store.recent_messages(limit=limit)
    finally:
        assistant.store.close()
    return {"messages": messages}


def memories(user_id: str) -> dict:
    assistant = assistant_for(user_id)
    try:
        items = assistant.store.list_memories("active")
    finally:
        assistant.store.close()
    return {"memories": [
        {"id": m.id, "text": m.text, "kind": m.kind, "status": m.status,
         "created_at": m.created_at} for m in items]}
